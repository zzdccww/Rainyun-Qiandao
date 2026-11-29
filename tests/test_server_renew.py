import os
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
import tempfile
import textwrap
import unittest
from unittest.mock import Mock, patch

import requests

from rainyun.api.client import RainyunAPI, RainyunAPIError
from rainyun.config import Config
from rainyun.scheduler.runner import MultiAccountRunner
from rainyun.server.manager import ServerManager


NOW = datetime(2026, 11, 29, 12)


class FixedDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW


def detail(days=2, price="2438", server_id=28815):
    return {
        "Data": {
            "ID": server_id,
            "ExpDate": int((NOW + timedelta(days=days)).timestamp()),
            "EggType": None,
        },
        "RenewPointPrice": {"7": price},
    }


class ServerRenewTests(unittest.TestCase):
    def setUp(self):
        clock = patch("rainyun.server.manager.datetime", FixedDateTime)
        clock.start()
        self.addCleanup(clock.stop)
        self.config = replace(
            Config.from_env({}),
            renew_product_ids=[28815],
            auto_renew=True,
            renew_threshold_days=7,
        )
        self.manager = ServerManager("test-key", self.config)
        self.api = Mock(spec=RainyunAPI)
        self.manager.api = self.api
        self.api.get_user_points.return_value = 92086
        self.api.get_server_ids.return_value = [28815]
        self.api.get_server_detail.side_effect = [detail(), detail(days=9)]

    def test_renews_target_seven_days_and_confirms_expiry(self):
        result = self.manager.check_and_renew()
        self.api.renew_server.assert_called_once_with(28815, days=7)
        self.assertTrue(result["success"])
        self.assertEqual(result["points"], 92086 - 2438)
        self.assertEqual(result["servers"][0]["days_remaining"], 9)
        self.assertTrue(result["servers"][0]["renewed"])
        self.assertIn("ID:28815", self.manager.generate_report(result))

    def test_does_not_renew_another_server(self):
        self.api.get_server_ids.return_value = [28815, 999]
        self.api.get_server_detail.side_effect = [detail(), detail(server_id=999), detail(days=9)]
        result = self.manager.check_and_renew()
        self.api.renew_server.assert_called_once_with(28815, days=7)
        self.assertTrue(result["success"])
        self.assertFalse(result["servers"][1]["renewed"])

    def test_not_due_skips_without_spending_points(self):
        self.api.get_server_detail.side_effect = [detail(days=13)]
        result = self.manager.check_and_renew()
        self.assertTrue(result["success"])
        self.assertEqual(result["points"], 92086)
        self.api.renew_server.assert_not_called()

    def test_threshold_uses_exact_time_instead_of_rounded_days(self):
        self.api.get_server_detail.side_effect = [detail(days=7.5)]
        result = self.manager.check_and_renew()
        self.assertTrue(result["success"])
        self.assertIn("未达阈值", self.manager.generate_report(result))
        self.api.renew_server.assert_not_called()

    def test_exact_seven_day_threshold_can_renew(self):
        self.api.get_server_detail.side_effect = [detail(days=7), detail(days=14)]
        self.assertTrue(self.manager.check_and_renew()["success"])
        self.api.renew_server.assert_called_once_with(28815, days=7)

    def test_disabled_auto_renew_skips(self):
        self.manager.auto_renew = False
        result = self.manager.check_and_renew()
        self.assertTrue(result["success"])
        self.api.renew_server.assert_not_called()

    def test_insufficient_points_fails_without_posting(self):
        self.api.get_user_points.return_value = 2437
        result = self.manager.check_and_renew()
        self.assertFalse(result["success"])
        self.assertIn("积分不足", result["errors"][0])
        self.api.renew_server.assert_not_called()

    def test_invalid_prices_never_use_historical_default(self):
        for price in [None, "", "bad", 0, -1, True, 2438.5]:
            with self.subTest(price=price):
                self.api.get_server_detail.side_effect = [detail(price=price)]
                result = self.manager.check_and_renew()
                self.assertFalse(result["success"])
                self.api.renew_server.assert_not_called()

    def test_integer_price_key_is_supported(self):
        data = detail()
        data["RenewPointPrice"] = {7: 2438}
        self.api.get_server_detail.side_effect = [data, detail(days=9)]
        self.assertTrue(self.manager.check_and_renew()["success"])

    def test_invalid_expiry_is_reported(self):
        data = detail()
        data["Data"]["ExpDate"] = None
        self.api.get_server_detail.side_effect = [data]
        result = self.manager.check_and_renew()
        self.assertFalse(result["success"])
        self.api.renew_server.assert_not_called()

    def test_missing_target_is_an_error(self):
        self.api.get_server_ids.return_value = []
        result = self.manager.check_and_renew()
        self.assertFalse(result["success"])
        self.assertIn("28815", self.manager.generate_report(result))
        self.api.renew_server.assert_not_called()

    def test_list_failure_cannot_look_like_no_servers(self):
        self.api.get_server_ids.side_effect = RainyunAPIError("list failed")
        self.assertFalse(self.manager.check_and_renew()["success"])
        self.api.renew_server.assert_not_called()

    def test_detail_failure_is_reported(self):
        self.api.get_server_detail.side_effect = RainyunAPIError("detail failed")
        self.assertFalse(self.manager.check_and_renew()["success"])
        self.api.renew_server.assert_not_called()

    def test_points_query_failure_is_reported(self):
        self.api.get_user_points.side_effect = RainyunAPIError("points failed")
        self.assertFalse(self.manager.check_and_renew()["success"])
        self.api.renew_server.assert_not_called()

    def test_renew_failure_is_reported(self):
        self.api.renew_server.side_effect = RainyunAPIError("renew failed")
        result = self.manager.check_and_renew()
        self.assertFalse(result["success"])
        self.assertFalse(result["servers"][0]["renewed"])
        self.assertEqual(result["points"], 92086)

    def test_success_response_without_changed_expiry_is_unconfirmed(self):
        self.api.get_server_detail.side_effect = [detail(), detail()]
        result = self.manager.check_and_renew()
        self.assertFalse(result["success"])
        self.assertFalse(result["servers"][0]["renewed"])
        self.api.renew_server.assert_called_once()

    def test_failed_confirmation_never_reposts_renewal(self):
        self.api.get_server_detail.side_effect = [detail(), RainyunAPIError("readback failed")]
        result = self.manager.check_and_renew()
        self.assertFalse(result["success"])
        self.api.renew_server.assert_called_once()

    def test_second_run_reads_new_expiry_and_skips(self):
        self.api.get_server_detail.side_effect = [detail(), detail(days=9), detail(days=9)]
        self.assertTrue(self.manager.check_and_renew()["success"])
        self.assertTrue(self.manager.check_and_renew()["success"])
        self.api.renew_server.assert_called_once()

    def test_invalid_whitelist_blocks_renewal(self):
        self.manager._whitelist_parse_error = True
        self.assertFalse(self.manager.check_and_renew()["success"])
        self.api.renew_server.assert_not_called()


class RenewalRequestTests(unittest.TestCase):
    def setUp(self):
        self.api = RainyunAPI("test-key", replace(Config.from_env({}), max_retries=3, retry_delay=0))

    def test_posts_seven_day_point_renewal_payload(self):
        response = Mock()
        response.json.return_value = {"code": 200, "data": {}}
        with patch("rainyun.api.client.requests.post", return_value=response) as post:
            self.api.renew_server(28815)
        self.assertTrue(post.call_args.args[0].endswith("/product/point_renew"))
        self.assertEqual(post.call_args.kwargs["json"], {
            "duration_day": 7, "product_id": 28815, "product_type": "rgs",
        })

    def test_post_timeout_never_retries(self):
        with patch("rainyun.api.client.requests.post", side_effect=requests.Timeout()) as post:
            with self.assertRaisesRegex(RainyunAPIError, "未自动重试"):
                self.api.renew_server(28815)
        post.assert_called_once()

    def test_get_timeout_can_retry(self):
        response = Mock()
        response.json.return_value = {"code": 200, "data": {"Points": 92086}}
        with patch("rainyun.api.client.requests.get", side_effect=[requests.Timeout(), response]) as get:
            self.assertEqual(self.api.get_user_points(), 92086)
        self.assertEqual(get.call_count, 2)

    def test_business_rejection_never_retries(self):
        response = Mock()
        response.json.return_value = {"code": 70007, "message": "not allowed"}
        with patch("rainyun.api.client.requests.post", return_value=response) as post:
            with self.assertRaisesRegex(RainyunAPIError, "70007"):
                self.api.renew_server(28815)
        post.assert_called_once()


class RenewalIntegrationTests(unittest.TestCase):
    def test_runner_propagates_manager_error_to_cron(self):
        account = SimpleNamespace(enabled=True, id="test", name="test", username="test", api_key="key")
        store = Mock(data=SimpleNamespace(accounts=[account], settings=SimpleNamespace()))
        with (
            patch("rainyun.scheduler.runner.Config.from_account", return_value=Config.from_env({})),
            patch("rainyun.scheduler.runner.ServerManager") as manager,
        ):
            manager.return_value.check_and_renew.return_value = {
                "success": False, "errors": ["renew failed"], "servers": [],
            }
            result = MultiAccountRunner(store).run_renew()[0]
        self.assertFalse(result.success)
        self.assertIn("renew failed", result.message)

    def test_workflow_config_passes_exact_whitelist_and_rejects_bad_ids(self):
        workflow = Path(__file__).resolve().parents[1] / ".github/workflows/rainyun.yml"
        source = workflow.read_text(encoding="utf-8")
        script = textwrap.dedent(source.split("          python - <<'PY'\n", 1)[1].split("          PY\n", 1)[0])
        with tempfile.TemporaryDirectory() as temp_dir:
            env = {"RAINYUN_USER": "test", "RAINYUN_PWD": "test", "RENEW_PRODUCT_IDS": "28815"}
            # 执行实际配置生成代码，不调用线上接口。
            original = Path.cwd()
            try:
                os.chdir(temp_dir)
                with patch.dict(os.environ, env, clear=True):
                    exec(compile(script, "workflow_config", "exec"), {})
                import json
                config = json.loads(Path("data/config.json").read_text(encoding="utf-8"))
                self.assertEqual(config["accounts"][0]["renew_products"], [28815])
                self.assertEqual(config["settings"]["renew_threshold_days"], 7)
                for value in ["oops", "28815,typo", "28815,", "0", "-1"]:
                    with self.subTest(value=value), patch.dict(os.environ, {**env, "RENEW_PRODUCT_IDS": value}, clear=True):
                        with self.assertRaises(SystemExit):
                            exec(compile(script, "workflow_config", "exec"), {})
            finally:
                os.chdir(original)


if __name__ == "__main__":
    unittest.main()

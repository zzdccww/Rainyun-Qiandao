"""
服务器管理模块
负责服务器到期检查、自动续费等业务逻辑
"""
import logging
from datetime import datetime, timedelta
from typing import Optional

from rainyun.api.client import RainyunAPI, RainyunAPIError
from rainyun.config import Config, get_default_config

logger = logging.getLogger(__name__)


class ServerInfo:
    """服务器信息"""

    def __init__(self, server_id: int, name: str, expired_at: int, renew_price: int):
        self.id = server_id
        self.name = name
        self.expired_at = expired_at  # Unix 时间戳
        self.renew_price = renew_price  # 续费 7 天所需积分

    @property
    def expired_datetime(self) -> datetime:
        """到期时间（datetime 对象）"""
        return datetime.fromtimestamp(self.expired_at)

    @property
    def days_remaining(self) -> int:
        """剩余天数"""
        delta = self.expired_datetime - datetime.now()
        return max(0, delta.days)

    @property
    def expired_str(self) -> str:
        """到期时间格式化字符串"""
        return self.expired_datetime.strftime("%Y-%m-%d %H:%M:%S")


class ServerManager:
    """服务器管理器"""

    def __init__(self, api_key: str, config: Optional[Config] = None):
        """
        初始化服务器管理器

        Args:
            api_key: 雨云 API 密钥
        """
        self.config = config or get_default_config()
        self.api = RainyunAPI(api_key, config=self.config)
        self.auto_renew = self.config.auto_renew
        self.renew_threshold = self.config.renew_threshold_days
        self.renew_product_ids = self.config.renew_product_ids
        self._whitelist_parse_error = self.config.renew_product_ids_parse_error
        self._query_errors: list[str] = []
        user = self.config.display_name or self.config.rainyun_user
        self._user_prefix = f"用户 {user} " if user else ""
        if not self._whitelist_parse_error:
            if self.renew_product_ids:
                logger.info(f"{self._user_prefix}白名单模式：只续费产品 {self.renew_product_ids}")
            else:
                logger.info(f"{self._user_prefix}白名单为空，将续费所有服务器")

    def get_all_servers(self) -> list:
        """
        获取所有服务器信息

        Returns:
            ServerInfo 对象列表
        """
        servers = []
        self._query_errors = []
        try:
            server_ids = self.api.get_server_ids()
            logger.info(f"{self._user_prefix}找到 {len(server_ids)} 台服务器")

            for sid in server_ids:
                try:
                    detail = self.api.get_server_detail(sid)
                    # API 返回格式：{"Data": {"ExpDate": 1770306863, ...}, "RenewPointPrice": {"7": 2258, "31": 10000}}
                    server_data = detail.get("Data", {})
                    expired_at = server_data.get("ExpDate", 0)
                    # 修复：ExpDate 缺失或无效时跳过该服务器，避免误续费
                    if type(expired_at) is not int or expired_at <= 0:
                        raise RainyunAPIError(f"服务器 {sid} 的 ExpDate 无效 ({expired_at})，跳过")
                    # 服务器名：尝试从 EggType 获取，否则用默认名
                    # 注意：EggType 可能为 null，需要安全处理
                    egg_type = server_data.get("EggType") or {}
                    egg_info = egg_type.get("egg") or {}
                    server_name = egg_info.get("title", f"游戏云-{sid}")
                    # 价格随套餐变化；没有有效报价时不使用历史默认价格扣费。
                    renew_price_map = detail.get("RenewPointPrice") or {}
                    raw_price = renew_price_map.get("7", renew_price_map.get(7))
                    if (
                        isinstance(raw_price, bool)
                        or not isinstance(raw_price, (str, int))
                        or not str(raw_price).strip().isdigit()
                        or int(raw_price) <= 0
                    ):
                        raise RainyunAPIError(f"服务器 {sid} 缺少有效的 7 天积分续费报价，跳过")
                    renew_price = int(raw_price)
                    server = ServerInfo(
                        server_id=sid,
                        name=server_name,
                        expired_at=expired_at,
                        renew_price=renew_price,
                    )
                    servers.append(server)
                    logger.info(
                        f"{self._user_prefix}  - {server.name} (ID:{sid}): 到期 {server.expired_str}, "
                        f"剩余 {server.days_remaining} 天, 续费 {renew_price} 积分/7天"
                    )
                except RainyunAPIError as e:
                    logger.error(f"{self._user_prefix}获取服务器 {sid} 详情失败: {e}")
                    if not self.renew_product_ids or sid in self.renew_product_ids:
                        self._query_errors.append(str(e))

        except RainyunAPIError as e:
            logger.error(f"{self._user_prefix}获取服务器列表失败: {e}")
            self._query_errors.append(str(e))

        return servers

    def _needs_renew(self, server: ServerInfo) -> bool:
        return server.expired_datetime <= datetime.now() + timedelta(days=self.renew_threshold)

    def _build_points_warning(self, servers: list[ServerInfo], points: int) -> dict | None:
        if self._whitelist_parse_error:
            return None
        whitelist_servers = self._get_whitelist_servers(servers)
        if not whitelist_servers:
            return None
        total_renew_cost = sum(s.renew_price for s in whitelist_servers)
        if points >= total_renew_cost:
            return None
        shortage = total_renew_cost - points
        days_needed = (shortage // 500) + (1 if shortage % 500 else 0)
        logger.warning(
            f"{self._user_prefix}⚠️ 积分预警！当前 {points}，续费所需 {total_renew_cost}，缺口 {shortage}"
        )
        return {
            "current": points,
            "needed": total_renew_cost,
            "shortage": shortage,
            "servers_count": len(whitelist_servers),
            "days_to_recover": days_needed,
        }

    def _get_whitelist_servers(self, servers: list[ServerInfo]) -> list[ServerInfo]:
        if self.renew_product_ids:
            return [s for s in servers if s.id in self.renew_product_ids]
        return servers

    def _attempt_auto_renew(self, server: ServerInfo, result: dict, status: dict) -> str | None:
        if self._whitelist_parse_error:
            message = f"{server.name} 即将到期，但白名单配置错误，自动续费已禁用"
            result["errors"].append(message)
            return message
        if self.renew_product_ids and server.id not in self.renew_product_ids:
            logger.info(f"{self._user_prefix}  ↳ 跳过：不在白名单中 (ID: {server.id})")
            return f"{server.name} 即将到期，但不在续费白名单中"
        if not self.auto_renew:
            return f"{server.name} 即将到期，但自动续费已关闭"

        if result["points"] >= server.renew_price:
            try:
                self.api.renew_server(server.id, days=7)
                result["points"] -= server.renew_price
                # 回读到期时间，通知中展示续费后的状态；此处失败也不重发续期。
                detail = self.api.get_server_detail(server.id)
                expired_at = detail.get("Data", {}).get("ExpDate")
                if type(expired_at) is not int or expired_at < server.expired_at + 7 * 86400:
                    raise RainyunAPIError("续期接口已返回成功，但到期时间尚未确认增加 7 天，请人工核对")
                server.expired_at = expired_at
                status["expired"] = server.expired_str
                status["days_remaining"] = server.days_remaining
                status["renewed"] = True
                result["renewed"].append(server.name)
                logger.info(f"{self._user_prefix}✅ {server.name} 续费成功！消耗 {server.renew_price} 积分")
                logger.info(
                    f"{self._user_prefix}服务器 {server.id} 续期后到期时间: {server.expired_str}"
                )
                return None
            except RainyunAPIError as e:
                logger.error(f"{self._user_prefix}❌ {server.name} 续费失败: {e}")
                message = f"{server.name} 续费或结果确认失败: {e}"
                result["errors"].append(message)
                return message
        warning = f"积分不足！{server.name} 需要 {server.renew_price}，当前 {result['points']}"
        logger.warning(f"{self._user_prefix}{warning}")
        result["errors"].append(warning)
        return warning

    def check_and_renew(self) -> dict:
        """
        检查所有服务器到期时间，必要时自动续费

        Returns:
            结果摘要字典：
            {
                "points": 当前积分,
                "servers": [服务器状态列表],
                "renewed": [续费成功的服务器],
                "warnings": [警告信息],
                "points_warning": 积分预警信息（如果有）
            }
        """
        result = {
            "points": 0,
            "servers": [],
            "renewed": [],
            "warnings": [],
            "points_warning": None,
            "errors": [],
            "success": True,
        }

        try:
            result["points"] = self.api.get_user_points()
            logger.info(f"{self._user_prefix}当前积分: {result['points']}")

            servers = self.get_all_servers()
            result["errors"].extend(self._query_errors)
            if self._whitelist_parse_error:
                result["errors"].append("续费白名单配置错误，自动续费已禁用")
            missing_ids = set(self.renew_product_ids) - {s.id for s in servers}
            if missing_ids:
                result["errors"].append(f"无法检查目标服务器: {sorted(missing_ids)}")
            result["points_warning"] = self._build_points_warning(servers, result["points"])

            for server in servers:
                server_status = {
                    "id": server.id,
                    "name": server.name,
                    "expired": server.expired_str,
                    "days_remaining": server.days_remaining,
                    "renew_price": server.renew_price,
                    "renewed": False,
                    "needs_renew": self._needs_renew(server),
                }

                if server_status["needs_renew"]:
                    logger.warning(
                        f"{self._user_prefix}⚠️ {server.name} 即将到期！剩余 {server.days_remaining} 天"
                    )
                    warning = self._attempt_auto_renew(server, result, server_status)
                    if warning:
                        result["warnings"].append(warning)
                else:
                    logger.info(
                        f"{self._user_prefix}{server.name} 剩余 {server.days_remaining} 天，未达到续费阈值 "
                        f"{self.renew_threshold} 天，跳过续费"
                    )

                result["servers"].append(server_status)

        except RainyunAPIError as e:
            logger.error(f"{self._user_prefix}服务器检查失败: {e}")
            result["errors"].append(f"API 调用失败: {e}")

        result["success"] = not result["errors"]
        for error in result["errors"]:
            if error not in result["warnings"]:
                result["warnings"].append(error)
        return result

    def generate_report(self, result: dict) -> str:
        """
        生成服务器状态报告（用于通知推送）

        Args:
            result: check_and_renew 返回的结果字典

        Returns:
            格式化的报告字符串
        """
        lines = [
            "━━━━━━ 服务器状态 ━━━━━━",
            f"💰 当前积分: {result['points']}",
        ]

        # 积分预警（放在最前面，醒目提示）
        if result.get("points_warning"):
            pw = result["points_warning"]
            lines.append("")
            lines.append("🚨 积分预警 🚨")
            lines.append(f"   续费 {pw['servers_count']} 台服务器需要: {pw['needed']} 积分")
            lines.append(f"   当前积分: {pw['current']}")
            lines.append(f"   缺口: {pw['shortage']} 积分")
            lines.append(f"   建议: 连续签到 {pw['days_to_recover']} 天可补足")

        if result["servers"]:
            lines.append("")
            for server in result["servers"]:
                status = "✅ 已续费" if server["renewed"] else ""
                skip_reason = ""
                if not server["renewed"]:
                    if self._whitelist_parse_error:
                        skip_reason = "⏭ 白名单配置错误，已禁用续费"
                    elif not server["needs_renew"]:
                        skip_reason = f"⏭ 未达阈值 {self.renew_threshold} 天"
                    elif self.renew_product_ids and server["id"] not in self.renew_product_ids:
                        skip_reason = "⏭ 不在白名单"
                    elif not self.auto_renew:
                        skip_reason = "⏭ 自动续费关闭"
                    else:
                        skip_reason = "⏭ 续费未执行（见警告）"
                days_emoji = (
                    "🔴"
                    if server["days_remaining"] <= 3
                    else "🟡"
                    if server["days_remaining"] <= 7
                    else "🟢"
                )
                lines.append(f"🖥️ {server['name']} (ID:{server['id']}, 续费: {server['renew_price']}积分/7天)")
                lines.append(
                    f"   {days_emoji} 剩余 {server['days_remaining']} 天 ({server['expired']}) {status} {skip_reason}".strip()
                )
        else:
            lines.append("📭 无服务器")

        if result["renewed"]:
            lines.append("")
            lines.append(f"🎉 本次续费: {', '.join(result['renewed'])}")

        if result["warnings"]:
            lines.append("")
            lines.append("⚠️ 警告:")
            for warning in result["warnings"]:
                lines.append(f"   - {warning}")

        return "\n".join(lines)

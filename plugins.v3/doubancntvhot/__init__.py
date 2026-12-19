"""豆瓣热门电视剧（仅国产）推荐源插件。

通过宿主 ``RecommendSource`` 事件向「获取媒体数据」动作注入一个自定义榜单来源，
只返回豆瓣热门电视剧榜中分类为国产剧的条目，供工作流直接过滤与订阅。
"""

import asyncio
import time
from typing import Any, Dict, List, Optional, Tuple

from app.plugins import _PluginBase
from app.schemas import RecommendMediaSource
from app.schemas.event import RecommendSourceEventData
from app.schemas.types import ChainEventType, MediaSource, MediaType
from app.sdk.config import settings
from app.sdk.events import Event, eventmanager
from app.sdk.logging import logger

#: 推荐源在宿主中的工作流 api_path（工作流「获取媒体数据」动作直接填写此值）
SOURCE_API_PATH = "plugin/DoubanCnTvHot/hot_tv"

#: 国产剧分类标识
_DOMESTIC_CATEGORY_IDS = ("tv.chinese",)

#: 无分类结果时的产地名称兜底
_DOMESTIC_COUNTRY_HINTS = ("中国大陆", "中国香港", "中国台湾", "中国")

#: 结果缓存有效期（秒）
_CACHE_TTL = 1800


class DoubanCnTvHot(_PluginBase):
    """向工作流提供「豆瓣热门电视剧（仅国产）」推荐来源。"""

    plugin_name = "豆瓣热门剧（国产）推荐源"
    plugin_desc = "向工作流「获取媒体数据」动作注册豆瓣热门电视剧榜单，并只保留国产剧条目。"
    plugin_icon = "douban.png"
    plugin_version = "1.1.1"
    plugin_label = "推荐"
    plugin_author = "yhroger168"
    plugin_config_prefix = "doubancntvhot_"
    plugin_order = 100
    auth_level = 1

    _enabled: bool = True
    # 最低年份（含），0 表示不限
    _min_year: int = 2026
    # 最低评分（含），None 表示不限
    _min_vote: Optional[float] = 6.0
    # 识别结果缓存：media_id -> 是否国产剧
    _domestic_cache: Dict[str, bool] = {}
    # 完整榜单结果缓存：page -> (时间戳, 条目列表)
    _list_cache: Dict[int, Tuple[float, List[Dict[str, Any]]]] = {}

    def init_plugin(self, config: Optional[Dict[str, Any]] = None) -> None:
        """初始化插件状态与年份、评分门槛配置。"""
        config = config or {}
        self._enabled = bool(config.get("enabled", True))
        try:
            self._min_year = int(config.get("min_year", 2026) or 0)
        except (TypeError, ValueError):
            self._min_year = 2026
        raw_vote = config.get("min_vote", 6.0)
        try:
            self._min_vote = None if raw_vote in (None, "") else float(raw_vote)
        except (TypeError, ValueError):
            self._min_vote = 6.0
        # 门槛可能变化，清空榜单缓存
        self._list_cache = {}

    def _pass_thresholds(self, item: Dict[str, Any]) -> bool:
        """判断条目是否满足最低年份与最低评分门槛。"""
        if self._min_year:
            raw_year = item.get("year")
            try:
                year = int(str(raw_year)[:4])
            except (TypeError, ValueError):
                return False
            if year < self._min_year:
                return False
        if self._min_vote is not None:
            raw_vote = item.get("vote_average")
            if raw_vote is None:
                return False
            try:
                if float(raw_vote) < self._min_vote:
                    return False
            except (TypeError, ValueError):
                return False
        return True

    def get_state(self) -> bool:
        """返回插件启用状态。"""
        return self._enabled

    @staticmethod
    def _is_domestic(info: Any) -> bool:
        """判断识别结果是否属于国产剧。"""
        classification = getattr(info, "classification", None)
        selection = None
        if classification is not None:
            selection = classification.effective or classification.recommended
        category_id = getattr(selection, "category_id", None)
        if category_id:
            return str(category_id) in _DOMESTIC_CATEGORY_IDS
        # 无分类结果时用产地兜底
        countries = getattr(info, "production_countries", None) or []
        for country in countries:
            name = getattr(country, "name", None) or (
                country.get("name") if isinstance(country, dict) else None
            )
            if name and any(hint in str(name) for hint in _DOMESTIC_COUNTRY_HINTS):
                return True
        return False

    @staticmethod
    def _item_identity(item: Dict[str, Any]) -> Tuple[str, str]:
        """提取媒体条目的来源与原生 ID。"""
        source = item.get("media_source") or "douban"
        media_id = item.get("media_id") or item.get("douban_id")
        return str(source), str(media_id or "")

    async def _classify_items(self, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """并发识别榜单条目，仅保留国产剧。"""
        from app.chain.media import MediaChain

        chain = MediaChain()
        semaphore = asyncio.Semaphore(6)
        pending: List[Dict[str, Any]] = []
        tasks = []

        async def classify(item: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[bool]]:
            source, media_id = self._item_identity(item)
            if not media_id:
                return item, None
            if media_id in self._domestic_cache:
                return item, self._domestic_cache[media_id]
            async with semaphore:
                try:
                    recognized = await chain.async_recognize_media(
                        mtype=MediaType.TV,
                        media_source=MediaSource(source),
                        media_id=media_id,
                    )
                except Exception as err:  # noqa: BLE001
                    logger.warning(f"豆瓣热门剧国产过滤：识别 {item.get('title')} 失败：{err}")
                    return item, None
            if not recognized:
                return item, None
            result = self._is_domestic(recognized)
            self._domestic_cache[media_id] = result
            return item, result

        for item in items:
            tasks.append(classify(item))
        results = await asyncio.gather(*tasks)
        kept: List[Dict[str, Any]] = []
        for item, domestic in results:
            if domestic is None:
                # 识别失败的条目保守丢弃，避免把非国产剧订阅进来
                pending.append(item)
                continue
            if domestic:
                kept.append(item)
        if pending:
            logger.info(f"豆瓣热门剧国产过滤：{len(pending)} 条无法判定产地，已跳过")
        return kept

    async def hot_tv(
        self,
        token: Optional[str] = None,
        page: int = 1,
        count: int = 20,
    ) -> List[Dict[str, Any]]:
        """返回豆瓣热门电视剧榜中只含国产剧的条目列表。

        :param token: 宿主内部调用时附带的 API 令牌
        :param page: 榜单页码
        :param count: 每页条目数
        :return: 过滤后的媒体条目字典列表
        """
        if token != settings.API_TOKEN:
            return []
        cached = self._list_cache.get(page)
        if cached and time.time() - cached[0] < _CACHE_TTL:
            return cached[1][:count]
        from app.chain.recommend import RecommendChain

        items = RecommendChain().douban_tv_hot(page=page, count=count) or []
        if not items:
            return []
        kept = await self._classify_items(list(items))
        kept = [item for item in kept if self._pass_thresholds(item)]
        self._list_cache[page] = (time.time(), kept)
        logger.info(
            f"豆瓣热门剧国产过滤：第 {page} 页 {len(items)} 条，保留国产剧 {len(kept)} 条"
        )
        return kept

    @eventmanager.register(ChainEventType.RecommendSource)
    def recommend_source(self, event: Event) -> None:
        """监听推荐来源事件，注入「豆瓣热门电视剧（仅国产）」工作流来源。"""
        if not self._enabled:
            return
        event_data: Optional[RecommendSourceEventData] = event.event_data
        if not event_data:
            return
        source = RecommendMediaSource(
            name="豆瓣热门电视剧（仅国产）",
            api_path=SOURCE_API_PATH,
            type="recommend.categoryTV",
        )
        if not event_data.extra_sources:
            event_data.extra_sources = [source]
        else:
            event_data.extra_sources.append(source)
        logger.info("豆瓣热门剧国产过滤：已注入工作流推荐来源")

    def get_api(self) -> List[Dict[str, Any]]:
        """返回插件提供的榜单 API 端点。"""
        return [
            {
                "path": "/hot_tv",
                "endpoint": self.hot_tv,
                "methods": ["GET", "POST"],
                "summary": "豆瓣热门电视剧（仅国产）",
                "description": "返回豆瓣热门电视剧榜单中仅国产剧条目，供工作流获取媒体数据动作使用",
                "allow_anonymous": True,
            }
        ]

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        """返回插件远程命令列表（本插件无命令）。"""
        return []

    def get_form(self) -> Tuple[Optional[List[dict]], Dict[str, Any]]:
        """返回插件配置表单与默认配置。"""
        return [
            {
                "component": "VForm",
                "content": [
                    {
                        "component": "VAlert",
                        "props": {
                            "type": "info",
                            "variant": "tonal",
                            "text": "启用后，工作流「获取媒体数据」动作会多出一个来源「豆瓣热门电视剧（仅国产）」。",
                        },
                    },
                    {
                        "component": "VSwitch",
                        "props": {"model": "enabled", "label": "启用插件"},
                    },
                    {
                        "component": "VRow",
                        "content": [
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 6},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "min_year",
                                            "label": "最低年份（含，0 为不限）",
                                            "type": "number",
                                        },
                                    }
                                ],
                            },
                            {
                                "component": "VCol",
                                "props": {"cols": 12, "md": 6},
                                "content": [
                                    {
                                        "component": "VTextField",
                                        "props": {
                                            "model": "min_vote",
                                            "label": "最低评分（含，留空为不限）",
                                            "type": "number",
                                        },
                                    }
                                ],
                            },
                        ],
                    },
                ],
            }
        ], {"enabled": True, "min_year": 2026, "min_vote": 6.0}

    def get_page(self) -> Optional[List[dict]]:
        """返回插件详情页面。"""
        return [
            {
                "component": "VAlert",
                "props": {
                    "type": "info",
                    "variant": "tonal",
                    "text": "工作流中「获取媒体数据」来源选择「豆瓣热门电视剧（仅国产）」即可，"
                    "榜单会按国产剧分类自动过滤掉韩剧、美剧等条目。",
                },
            }
        ]

    def stop_service(self) -> None:
        """停止插件（无后台服务，无需清理）。"""
        return None

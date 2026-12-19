"""凤凰PT 站点索引器扩展插件。"""

from typing import Any, Dict, List, Optional, Tuple

from app.plugins import _PluginBase
from app.sdk.logging import logger
from app.sdk.network import SitesHelper


class PhoenixPTIndexer(_PluginBase):
    """向 MoviePilot 内建索引器注册凤凰PT（pt.521.best）站点配置。"""

    plugin_name = "凤凰PT索引器"
    plugin_desc = "扩展内建索引器，补充凤凰PT（pt.521.best）站点解析配置，使站点可被新增、搜索与订阅。"
    plugin_icon = "phoenixpt.png"
    plugin_version = "1.0.1"
    plugin_label = "站点"
    plugin_author = "yhroger168"
    plugin_config_prefix = "phoenixptindexer_"
    plugin_order = 100
    auth_level = 1

    _enabled: bool = False

    def init_plugin(self, config: Optional[Dict[str, Any]] = None) -> None:
        """根据插件配置初始化，并向内建索引器注册凤凰PT站点配置。"""
        self._enabled = True if not config else bool(config.get("enabled", True))
        self._register_indexer()

    @staticmethod
    def _indexer_domain() -> str:
        """
        返回凤凰PT使用的规范站点域名键。

        宿主新增站点时会用 ``extract_domain`` 把 ``https://pt.521.best/`` 归一化为
        两级域名 ``521.best``，索引器必须按同一域名键注册，否则 ``site.add`` 查不到。
        """
        return "521.best"

    @staticmethod
    def _build_indexer() -> Dict[str, Any]:
        """构造凤凰PT（NexusPHP）站点索引配置。"""
        return {
            "id": "fenghuangpt",
            "name": "凤凰PT",
            "domain": "https://pt.521.best/",
            "encoding": "UTF-8",
            "public": False,
            "result_num": 100,
            "timeout": 30,
            "search": {
                "paths": [
                    {
                        "path": "torrents.php",
                        "method": "get",
                    }
                ],
                "params": {
                    "search": "{keyword}",
                    "search_area": 4,
                },
                "batch": {
                    "delimiter": " ",
                    "space_replace": "_",
                },
            },
            "browse": {
                "path": "torrents.php?page={page}",
                "start": 0,
            },
            "torrents": {
                "list": {
                    "selector": 'table.torrents > tr:has("table.torrentname")'
                },
                "fields": {
                    "id": {
                        "selector": 'a[href*="details.php?id="]',
                        "attribute": "href",
                        "filters": [
                            {
                                "name": "re_search",
                                "args": ["\\d+", 0],
                            }
                        ],
                    },
                    "title_default": {
                        "selector": 'a[href*="details.php?id="]'
                    },
                    "title_optional": {
                        "optional": True,
                        "selector": 'a[title][href*="details.php?id="]',
                        "attribute": "title",
                    },
                    "title": {
                        "text": "{% if fields['title_optional'] %}{{ fields['title_optional'] }}{% else %}{{ fields['title_default'] }}{% endif %}"
                    },
                    "details": {
                        "selector": 'a[href*="details.php?id="]',
                        "attribute": "href",
                    },
                    "download": {
                        "selector": 'a[href*="download.php?id="]',
                        "attribute": "href",
                    },
                    "imdbid": {
                        "optional": True,
                        "selector": "div.imdb_100 > a",
                        "attribute": "href",
                        "filters": [
                            {
                                "name": "re_search",
                                "args": ["tt\\d+", 0],
                            }
                        ],
                    },
                    "date_elapsed": {
                        "selector": "td:nth-child(4) > span",
                        "optional": True,
                    },
                    "date_added": {
                        "selector": "td:nth-child(4) > span",
                        "attribute": "title",
                        "optional": True,
                    },
                    "size": {
                        "selector": "td:nth-child(5)"
                    },
                    "seeders": {
                        "selector": "td:nth-child(6)"
                    },
                    "leechers": {
                        "selector": "td:nth-child(7)"
                    },
                    "grabs": {
                        "selector": "td:nth-child(8)"
                    },
                    "downloadvolumefactor": {
                        "case": {
                            "img.pro_free": 0,
                            "img.pro_free2up": 0,
                            "img.pro_50pctdown": 0.5,
                            "img.pro_50pctdown2up": 0.5,
                            "img.pro_30pctdown": 0.3,
                            "*": 1,
                        }
                    },
                    "uploadvolumefactor": {
                        "case": {
                            "img.pro_50pctdown2up": 2,
                            "img.pro_free2up": 2,
                            "img.pro_2up": 2,
                            "*": 1,
                        }
                    },
                    "description": {
                        "selector": "td:nth-child(2) > table > tr > td.embedded > span[style]",
                        "contents": -1,
                        "optional": True,
                    },
                    "labels": {
                        "selector": "td:nth-child(2) > table > tr > td.embedded > span.tags",
                        "optional": True,
                    },
                },
            },
        }

    def _register_indexer(self) -> None:
        """向内建索引器注册凤凰PT站点配置，已存在时跳过。"""
        try:
            helper = SitesHelper()
            if helper.get_indexer(self._indexer_domain()):
                logger.info("凤凰PT 索引配置已存在，跳过注册")
                return
            helper.add_indexer(domain=self._indexer_domain(), indexer=self._build_indexer())
            logger.info("凤凰PT 索引配置注册完成")
        except Exception as err:  # noqa: BLE001
            logger.error(f"注册凤凰PT 索引配置失败：{err}")

    def get_state(self) -> bool:
        """返回插件启用状态。"""
        return self._enabled

    @staticmethod
    def get_command() -> List[Dict[str, Any]]:
        """返回插件远程命令列表（本插件无命令）。"""
        return []

    def get_api(self) -> List[Dict[str, Any]]:
        """返回插件 API 列表（本插件无 API）。"""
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
                            "text": "启用后自动向内建索引器注册凤凰PT（pt.521.best）站点配置，无需填写其他参数。",
                        },
                    },
                    {
                        "component": "VSwitch",
                        "props": {
                            "model": "enabled",
                            "label": "启用插件",
                        },
                    },
                ],
            }
        ], {"enabled": True}

    def get_page(self) -> Optional[List[dict]]:
        """返回插件详情页面。"""
        return [
            {
                "component": "VAlert",
                "props": {
                    "type": "info",
                    "variant": "tonal",
                    "text": "凤凰PT（pt.521.best）索引配置已注册，可在站点管理中使用站点 Cookie 新增站点。",
                },
            }
        ]

    def stop_service(self) -> None:
        """停止插件（索引器注册无需清理）。"""
        return None

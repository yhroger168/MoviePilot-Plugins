# PhoenixPTIndexer（凤凰PT 索引器扩展）

为 MoviePilot 内建索引器补充 **凤凰PT（`pt.521.best`，NexusPHP）** 的站点解析配置，
使该站点可以在「站点管理」中新增、参与搜索与订阅。

同目录 `indexer.json` 是注册给 `SitesHelper().add_indexer()` 的完整索引器 JSON 备份，
插件代码里的 `_build_indexer()` 与它保持一致。

## 关键点（踩过的坑）

- **注册域名键必须是 `521.best`，不是 `pt.521.best`。**
  MoviePilot 执行 `site.add` 时会先用 `extract_domain()` 把 `https://pt.521.best/`
  归一化为两段式域名 `521.best`，再用这个键去查索引器。若按 `pt.521.best` 注册，
  `site.supporting` 里能看到条目，但新增站点仍报「该站点不支持，请检查站点域名是否正确」。
- 索引器自身的 `domain` 字段仍然是完整入口地址 `https://pt.521.best/`。
- 站点为 NexusPHP（登录页 `login.php`，种子列表 `torrents.php`，下载 `download.php?id=`）。

## 升级镜像后如何恢复

源码与备份都在 `/config/local-plugins`（持久化配置卷，重建镜像不会丢）。

1. 确认系统设置 `PLUGIN_LOCAL_REPO_PATHS` 包含 `/config/local-plugins`
   （插件市场读取本地仓库依赖此配置）。
2. 插件市场里找到「凤凰PT索引器 / PhoenixPTIndexer」安装，或调用 `plugin.install`。
3. 插件加载时会自动调用 `SitesHelper().add_indexer(domain="521.best", indexer=...)`，
   日志 `/config/logs/plugins/phoenixptindexer.log` 应出现「凤凰PT 索引配置注册完成」。
4. 在站点管理里重新新增 `https://pt.521.best/` 并填写 Cookie / User-Agent
   （站点记录不随插件走，升级后需要重新添加）。

若不想用插件，也可以手工执行一次注册（等价于插件做的事）：

```python
from app.application.site.sites import SitesHelper
import json
indexer = json.load(open("/config/local-plugins/plugins.v3/phoenixptindexer/indexer.json", encoding="utf-8"))
SitesHelper().add_indexer(domain="521.best", indexer=indexer)
```

## 验证

- `site.supporting` 返回的映射中应出现 `521.best -> 凤凰PT`。
- 在站点管理新增 `https://pt.521.best/` 成功，站点 domain 显示 `521.best`。
- 站点测试在未填 Cookie 时提示「Cookie已失效！」属正常。

## 索引器 JSON

见同目录 `indexer.json`。

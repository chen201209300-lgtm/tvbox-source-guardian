# TVBox 源管家 · Source Guardian v3

线上地址（保持不变）：https://chen201209300-lgtm.github.io/tvbox-source-guardian/

本项目使用 GitHub Pages + GitHub Actions 免费部署。每 6 小时执行一次授权源检测；修改源码或来源清单后也会触发检测和部署。来源需连续两次健康检查才进入稳定可用列表，连续三次失败后暂停；暂停来源连续两次恢复成功后可重新启用。多仓配置会在授权根配置的范围内递归展开（最多 2 层、40 个仓、100 个站点），再抽测站点 API。授权依据必须明确覆盖被引用的子仓和站点。

## 自动发现

每次自动任务都会通过 GitHub 官方 Search API 搜索 TVBox 配置生态、免费地面电视/公开直播目录、公有领域媒体 API 和 Creative Commons 媒体目录，并生成 `discovery-candidates.json`。候选包含仓库链接、声明的代码许可证、最近更新时间和审核状态。自动任务会检查最多 12 个 GitHub 仓库的元数据与最多 3 个静态 JSON/M3U/TXT 文件，并对每份多仓配置最多读取 3 个显式引用的公网子配置，识别 TVBox 单仓 `sites`、多仓 `urls`、M3U 播放列表结构。所有读取限制为 1MB，并拒绝非公网地址及指向非公网地址的重定向。提取配置内声明的站点 API 地址作为待审候选；`.js` / `.jar` 等远程脚本引用单独标记，不作为 API。不会执行仓库脚本、爬虫、JS Spider 或远程插件，也不会请求提取出的第三方站点 API。提取 API 不等于搜索/详情通过，更不等于授权或能播放。只有人工确认具体媒体/接口授权后，才可登记到 `sources.json` 进入深度检测。

## 自动候选检查字段

- `repo_available`：GitHub 仓库元数据是否可读取。
- `config_files_checked` / `valid_config_files`：静态配置文件检查数量及结构有效数量。
- `site_api_candidates`：从配置中提取的站点 API 地址，仅作待审核清单，不会发起请求。
- `site_apis_tested=false`、`media_playback_tested=false`：明确标记尚未做第三方 API 或媒体播放验证。

GitHub 搜索 API 有速率限制，自动发现任务会控制请求频率；若达到限制，保留部分结果并在 `errors` 中记录错误。参见 GitHub 官方[速率限制说明](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)。

## 检测层级

1. HTTP：远端是否返回成功状态。
2. JSON / 配置结构：识别 TVBox 单仓 `sites`、多仓 `urls`。
3. 站点搜索：对已登记授权的苹果 CMS 兼容 API 发起关键词搜索。
4. 详情接口：从搜索样本取 ID 请求详情。
5. 媒体解码：可选使用 ffprobe 探测详情返回的公网播放流。
6. 影视仓实际播放：只能在目标设备和具体客户端中验证，云端永远不会伪报此项成功。

## 添加你有权检测的来源

编辑 `sources.json` 的 `sources` 数组：

旧版已有的三个来源已保存在 `pending_review`，不会被主动探测或推荐；确认具备相应使用/检测授权后，再迁移到 `sources` 并填写授权依据。

```json
{
  "sources": [{
    "name": "我的授权接口",
    "url": "https://example.org/tvbox.json",
    "kind": "tvbox_config",
    "authorized": true,
    "authorization_basis": "自有服务 / 已获接口运营方书面许可",
    "probe_keyword": "测试关键词",
    "max_sites": 30,
    "allow_media_decode": false
  }]
}
```

`authorized` 是维护者的授权声明，不是系统作出的法律认定。未明确确认授权或未填写依据的来源会被跳过。不要提交账号密码、Cookie、令牌或私有播放链接。

## 支持范围与限制

- 单仓 JSON、常见多仓 `urls`、自定义配置网址、粘贴 JSON（浏览器端结构分析）。
- 对登记的苹果 CMS 兼容 API 进行搜索与详情抽测。
- ffprobe 成功只说明 GitHub Actions 所在云端能解码样本流；地区、运营商、防盗链和 DRM 均可能导致设备端不同。HTTP 检测会校验初始地址及每次重定向目标，阻止跳转到非公网地址。
- GitHub Pages 是静态托管，没有服务端代理。浏览器检测任意第三方网址时仍受对方 CORS 策略限制；云端定时检测不受浏览器 CORS 限制。
- 不会自动抓取或推荐未经确认授权的影视源，也不托管、不分发影视内容。

## 开发与测试

```bash
python -m py_compile monitor.py
python -m unittest discover -s tests -v
python monitor.py
```

部署由 `.github/workflows/check.yml` 完成。Pages Artifact 名称包含 run_id 和 run_attempt，避免重跑时同名 Artifact 冲突；部署前等待 Artifact 元数据完成索引。


## 真正可用的开放授权影片库

网站新增独立影片目录：自动查询 Internet Archive 的电影索引，逐条读取项目元数据，只接受明确匹配 CC0、公有领域标记、CC BY 或 CC BY-SA 白名单的许可声明；只挑选公开 MP4 文件，并执行 HTTP Range 探测及 GitHub Actions 环境中的 ffprobe 媒体探测。生成 `legal-media.json` 和 `legal-media.m3u`，网页支持关键词搜索、浏览器播放、复制直链及下载 M3U 导入影视仓。

许可白名单不包含 CC BY-NC、CC BY-ND、未知许可或无许可声明项目。仅凭上传者自填许可不足以证明权利，因此额外要求条目属于 Prelinger 官方策展馆藏；排除普通用户上传的同许可标记条目。Prelinger 说明其在线馆藏中每个影片均经过版权状态检查，但具体作品仍以条目页所列 CC 许可为准。每个条目均链接回 Internet Archive 原始页面供核验。云端媒体探测成功不代表用户所在地或影视仓客户端一定能播放；设备播放状态明确保持为未验证。该目录不是未经授权第三方影视源的替代包装，也不收录破解、盗版或付费源。

数据接口依据：Internet Archive [Metadata API](https://archive.org/developers/md-read.html) 与 [metadata 字段说明](https://internetarchive.readthedocs.io/en/stable/metadata.html)。
\n\n## 公布的 Xtream Movies 源\n\n网站展示 Archive Watch 公开发布的 Xtream Codes Movies/VOD 接入信息，并由 `archivewatch_probe.py` 每次自动任务执行只读检测：登录、VOD 分类、影片列表、影片详情及最多三个样本的 ffprobe。该服务在其官网公开服务器和演示账号，并提供 IPTV 集成说明。仅建议使用 Movies/VOD；其版权审查说明明确表示电视连续剧尚未经过同等版权审核，因此本项目不将 Series 标记为已验证。服务商的版权筛选并非法律保证，逐片信息仍以其 vetting 说明为准。\n\n- Provider: https://archivewatch.org/\n- IPTV integration: https://archivewatch.org/ (Feeds & Integrations)\n- Rights / playback vetting: https://archivewatch.org/vetting/\n
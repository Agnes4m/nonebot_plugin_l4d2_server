<!-- markdownlint-disable MD026 MD031 MD033 MD036 MD041 MD046 MD051 -->
<div align="center">
  <img src="https://raw.githubusercontent.com/Agnes4m/nonebot_plugin_l4d2_server/main/image/logo.png" width="180" height="180"  alt="AgnesDigitalLogo">
  <br>
  <p><img src="https://s2.loli.net/2022/06/16/xsVUGRrkbn1ljTD.png" width="240" alt="NoneBotPluginText"></p>
</div>

<div align="center">

# nonebot_plugin_l4d2_server 1.6.0

_✨Nonebot & Left 4 Dead 2 server 操作 ✨_

<div align = "center">
        <a href="https://agnes4m.github.io/l4d2/" target="_blank">文档</a> &nbsp; · &nbsp;
        <a href="https://agnes4m.github.io/l4d2/reader/#%E5%8A%9F%E8%83%BD-%E6%8C%87%E4%BB%A4-%F0%9F%A4%94" target="_blank">指令列表</a> &nbsp; · &nbsp;
        <a href="https://agnes4m.github.io/l4d2/bug/">常见问题</a>
</div><br>

<img src="https://img.shields.io/badge/python-3.10+-blue?logo=python&logoColor=edb641" alt="python">
<a href ="LICENSE">
<img src="https://img.shields.io/github/license/Agnes4m/nonebot_plugin_l4d2_server" alt="l4logo">
</a>
<img src="https://img.shields.io/badge/nonebot-2.1.0+-red.svg" alt="NoneBot">
<a href="https://pypi.python.org/pypi/nonebot_plugin_l4d2_server">
<img src="https://img.shields.io/pypi/v/nonebot_plugin_l4d2_server?logo=python&logoColor=edb641" alt="python">
</a>
</br>
<a href="https://github.com/astral-sh/ruff">
<img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/charliermarsh/ruff/main/assets/badge/v2.json" alt="ruff">
</a>
<a href="https://github.com/psf/black">
<img src="https://img.shields.io/badge/code%20style-black-000000.svg?logo=python&logoColor=edb641" alt="black">
</a>

<img src="https://img.shields.io/badge/alconna-0.58.3+-red.svg" alt="NoneBot">

<a href="https://github.com/Agnes4m/nonebot_plugin_l4d2_server/issues">
        <img alt="GitHub issues" src="https://img.shields.io/github/issues/Agnes4m/nonebot_plugin_l4d2_server" alt="issues">
</a>

<a href="https://pypi.python.org/pypi/nonebot_plugin_l4d2_server">
    <img src="https://img.shields.io/pypi/dm/nonebot_plugin_l4d2_server" alt="pypi download">
</a>
</br>
<a href="https://jq.qq.com/?_wv=1027&k=HdjoCcAe">
        <img src="https://img.shields.io/badge/QQ%E7%BE%A4-399365126-orange?style=flat-square" alt="QQ Chat Group">
</a>
</div>

## 功能

- `l4d2帮助` 帮助指令

### 自定义服务器

- 在 json 文件设置的前缀指令，例如设置"云"，则指令 云 输出组服务器，云 1 输出 1 号服务器

### SourceBans++

- 通过 [SourceBans++](https://sbpp.github.io/) 获取服务器的 ban 信息，自动导入ip

### 配置管理

- l4 图片开启/关闭 超管指令 可以修改输出单图是否为图片输出
- l4 查找用户 在已知服务器中查找
- l4 工坊下载 提供创意工坊 id 下载到服务器和群聊

### 自定义服务器列表背景图片

`/云` 等组查询输出的服务器列表（HTML）图支持自定义背景。`/云1` 这类具体服查询**不受影响**，固定使用深蓝灰纯色背景。

```
<data_dir>/custom_backgrounds/   ← 放任意张图即可；插件会随机抽一张
```

`<data_dir>` 固定为 `<cwd>/data/nonebot_plugin_l4d2_server/`（见下文「数据目录」），
**不可通过配置改位置**。旧版本里 `L4_PATH` 这个旋钮已经移除，现在设了也不生效。

使用步骤：

1. 找到 `<data_dir>/custom_backgrounds/`（即 `<cwd>/data/nonebot_plugin_l4d2_server/custom_backgrounds/`，与 `云.json` 等组文件同级）；
2. 把你想要的背景图放入该目录，支持 `.jpg` / `.jpeg` / `.png` 格式，可放多张；
3. 完成。下一次查询即会使用新背景。

> 目录会在插件启动时自动创建，无需手动建。

默认列表与帮助图共用配色和页眉。组内在线数与有人数显示在页眉，本页玩家数和满员数单独统计。发送组名加编号可查看详情。开启 L4_SIMPLE_LIST 或 HTML 渲染失败时，PIL 简版保留人数、地图、状态与无响应编号，不显示玩家名单和自定义背景。

**查找顺序**：

- `/云`（服务器列表）：从 `<data_dir>/custom_backgrounds/` 所有图片中**随机抽一张**；目录为空时使用浅色主题底色
- `/云1`（单服务器卡）：沿用帮助图的深色页眉，显示人数、空位、延迟和玩家表格

**选择规则**：

- 目录中有多张图时，每次查询**随机抽取**一张；
- 想只用某张图，把其余图片删掉或移走；
- 替换同名图片会按文件修改时间自动重新加载，无需重启；
- **建议尺寸**：竖图（如 1080×1920），按列表高度等比裁切。

## 安装

以下提到的方法 任选**其一** 即可

<details open>
<summary>[推荐] 使用 nb-cli 安装</summary>
在 nonebot2 项目的根目录下打开命令行, 输入以下指令即可安装

```bash
nb plugin install nonebot-plugin-l4d2-server
```

</details>

<details>
<summary>使用包管理器安装</summary>
在 nonebot2 项目的插件目录下, 打开命令行, 根据你使用的包管理器, 输入相应的安装命令

<details>
<summary>pip</summary>

```bash
pip install nonebot-plugin-l4d2-server
```

</details>
<details>
<summary>pdm</summary>

```bash
pdm add nonebot-plugin-l4d2-server
```

</details>
<details>
<summary>poetry</summary>

```bash
poetry add nonebot-plugin-l4d2-server
```

</details>
<details>
<summary>conda</summary>

```bash
conda install nonebot-plugin-l4d2-server
```

</details>
</details>

### 出图依赖：nonebot-plugin-htmlkit

出图默认走 `nonebot-plugin-htmlkit` → [litehtml](https://github.com/litehtml/litehtml)，
纯 C++ 本地渲染，**默认不需要 Chromium / Playwright**，也不用 `playwright install`，
Windows / Linux 都有预编译 wheel，装上即用（比原来的 Playwright 方案省几百 MB
内存和一次浏览器冷启动）。需要和浏览器完全一致的排版时，可以按机器切到
Playwright 后端，见本节末尾「可选：回退到 Playwright（Chromium）出图」。

代价是 litehtml 的 CSS 支持比 Chromium 少：`display:flex`、`display:grid`、
`calc()`、`position:absolute` 这类都不支持，模板必须用块级 / 表格 / 浮动布局。
`render/templates/` 下的模板已按这个约束重写。

> 如果从旧版本升级过来、又不需要 Chromium 后端，可以把 `playwright` 卸载、
> `~/.cache/ms-playwright` 目录删掉，省 300 MB+ 空间。

#### 可选：回退到 Playwright（Chromium）出图

litehtml 的排版和浏览器总有细差，换一台机器可能就偏几像素。默认后端仍是
litehtml，但可以按机器切到 Chromium：

```
L4_RENDER_ENGINE=litehtml  # litehtml（默认）/ auto / playwright
```

- `auto`：装了 `nonebot-plugin-htmlrender` + `playwright` 就用 Chromium，否则 litehtml。
- `playwright`：显式要求 Chromium；依赖缺失时**打 warning 并回退 litehtml**，不会不出图。
- `litehtml`：只用本地渲染，永远不碰浏览器。

要用 Chromium 得自己装（不在插件依赖里，避免给所有人塞 300 MB）：

```bash
pip install nonebot-plugin-htmlrender playwright
playwright install chromium
# 旧发行版还可能需要：playwright install-deps chromium
# （缺 libnss3 / libatk / libgbm / libxkbcommon 时 Chromium 起不来）
```

装了 extras 的话一条命令也行（等价于上面两行，之后仍要 `playwright install`）：

```bash
pip install "nonebot-plugin-l4d2-server[playwright]"
playwright install chromium
```

extras 锁定 `nonebot-plugin-htmlrender>=0.6.7,<0.8`；如果你装的是 0.8.x，
插件内的引擎层也做了兼容（0.8 起 `html_to_pic` 换成 `render_html`）。

Playwright 出图失败（浏览器没装、缺系统库）时会自动回落 litehtml，日志里会写明
常见原因。启动时还会打一行 `[l4] 出图后端：...`，远程排障先看这行。

## 主要功能

- [x] 求生服务器-本地多路径操作（传地图等）
- [x] 批量查询指定 ip 服务器状态和玩家
- [x] 组查询（如 `云`）默认只列有人的服务器，`云全` 列出全部（含没人 / 不在线）；默认 31～128 台自动转换成双栏图
- [x] connect 指令直接呼出服务器信息
- [x] 根据用户名，在已知服务器搜索玩家信息
- [x] **服务器订阅 / 收藏 + 定时推送**（v1.4.0）：上线 / 离线 / 玩家数突变时自动通知群
- [x] **单服 CRUD 指令**（v1.4.0）：不用手动编辑 JSON
- [x] **创意工坊批量并发下载**（v1.4.0）：流式写入 + 进度回报
- [x] **组查询快扫**：两轮短超时探测 + 离线负缓存，67 台组冷查询 5.7-7.7s → 2.2-2.6s，且在线服识别更准
- [x] **历史巡检**：每小时记录全组在线状态，离线服指数退避、有人的服额外加密采样，供 `l4热力图` / `l4趋势` / `l4热门地图` 使用
- [x] **在线趋势折线图**：`l4趋势 云 1 7`，按真实采样时间轴画人数曲线，比格状热力图直观
- [x] **热门地图排行**：`l4热门地图 云 30`，统计组内地图使用热度
- [x] **服务器恢复提醒**：群里查一台离线服会登记，默认每 3 分钟复查，恢复后 @ 当时查询的人

## 指令速览

| 指令 | 显示内容 |
| --- | --- |
| 云 / 云全 | 有人的服优先显示未满房间，云全按原编号顺序列出全部 |
| 云空 / 云缺 | 空服 / 有人且未满的服 |
| 云推荐 | 最多 3 台有人、有空位且无需密码的服，优先低延迟、接近 65% 容量和不同地图 |
| 云43 | 查看玩家、时长、人数和地图，编号不随排序变化 |
| l4查找 --提醒 云 小明 | 在指定服组首次发现同名玩家时，在原群提醒一次 |
| l4查找 --列表 | 查看自己在本群登记的找人提醒 |
| l4查找 --取消 云 小明 | 取消一条，省略组名和昵称则清空自己在本群的找人提醒 |
| l4诊断 云 | 管理员查看每台服最近 30 次状态查询的成功率、平均延迟和最近失败原因，缓存命中不重复计数 |

找人提醒仅支持 OneBot V11 群聊，按完整昵称匹配，忽略大小写，无法验证同名玩家身份。只巡检已订阅的组，名单缺失时可能漏报。每人在每个群最多登记 5 条。订阅保存在数据目录的 `subscriptions/players.json`，有效期沿用 `L4_WAIT_TTL`，默认 1 小时。检查间隔 `L4_FRIEND_INTERVAL` 默认 120 秒，非零值最低按 30 秒执行，0 关闭。

地图代码会转换为战役和章节。可设置 `L4_MAP_ALIASES='{"abc":"自定义战役","abc_m2":"自定义战役 · 车站"}'`，使用小写代码，完整名称优先于前缀。未知地图保留原名。

### 群聊空位提醒

发送 `l4等位 云1` 等一个空位，或 `l4等位 云1 2` 等至少两个空位。重复登记同一编号会更新人数并重新计时。用 `l4等位列表` 查看自己在本群的登记，`l4取消等位 云1` 取消一条，`l4取消等位` 取消自己在本群的全部登记。

从下一轮巡检开始检查，满足条件后在原群 @ 发起人一次。开启图片时附单服详情图，同时开启 `L4_CONNECT` 和 `L4_SHOW_IP` 时再发可复制的直连文字。提醒按登记时的服务器地址跟踪，不预留游戏位置。等位数据保存在数据目录的 `subscriptions/slots.json`。

| 配置 | 默认值 | 用途 |
|---|---|---|
| `L4_WAIT_INTERVAL` | 30 | 检查间隔秒数，设为 0 后重启关闭登记和巡检 |
| `L4_WAIT_TTL` | 3600 | 提醒有效期秒数，至少 60 秒 |
| `L4_WAIT_MAX` | 200 | 全部群合计登记上限 |

发送 `l4d2帮助` 查看玩家页，`l4d2帮助 管理` 查看管理页。两页都支持在末尾加 `--text`。关闭图片时自动发文字。示例里的“云”可替换为任意已配置的组名。显示管理帮助不会授予执行权限。


| 指令 | 别名 | 权限 | 用途 |
|---|---|---|---|
| `l4收藏 <组> <id>` | `l4fav`、`l4_favorite` | — | 在群聊触发，自动记住本群为推送目标 |
| `l4取关 <组> <id>` | `l4unfav`、`l4_unfavorite` | — | 取消本群订阅（不影响其他群） |
| `l4收藏列表` | `l4favlist`、`l4_list_favorites` | — | 列出本群订阅 |
| `l4通知目标 <组> <id> <群号>` | `l4notifytarget` | SUPERUSER | 把订阅的推送目标改成别的群 |
| `l4添加服务器 <组> host:port` | `l4_add_server`、`l4addserver` | SUPERUSER | 新增单服到指定组 |
| `l4删除服务器 <组> <id或ip>` | `l4_del_server`、`l4delserver` | SUPERUSER | 删除组内单服 |
| `l4修改服务器 <组> <id> <新ip>` | `l4_edit_server`、`l4editserver` | SUPERUSER | 改单服 ip |
| `l4查看组 <组>` | `l4showgroup`、`l4列服务器` | SUPERUSER | 列组成员 + 在线状态 |
| `l4创意工坊 id1,id2 id3` | — | `l4_permission_set` | 批量并发下载（逗号/空格/换行分隔） |
| `l4热力图 <组> [天数]` | `l4_heatmap`、`l4heatmap` | — | 整组按星期×小时的在线总人数（1-30 天） |
| `l4趋势 <组> [天数]` | `l4_trend`、`l4trend`、`l4趋势图` | — | 整组在线人数折线图，按真实采样时间轴绘制（1-30 天） |
| `l4热门地图 [组] [天数]` | `l4_topmaps`、`l4topmaps`、`l4地图排行` | — | 地图热度排行；不传组名统计全部组（1-90 天） |

服务器组维护类指令同样需要 **SUPERUSER**，因为它们会整体改写或清空组数据：

| 指令 | 别名 | 用途 |
|---|---|---|
| `l4添加组 <组> <SourceBans URL>` | `l4addban`、`l4添加ban` | 从 SourceBans 页面拉取并导入一个服务器组 |
| `l4刷新组` | `l4reloadsb` | 重新拉取全部组的 SourceBans 页面 |
| `l4列组` | `l4listgroup`、`l4listgroups` | 列出已配置的组 |
| `l4删除组 <组>` | `l4delgroup` | 删除组文件及其来源绑定 |
| `l4解绑来源 <组>` | `l4删除页`、`l4delpage` | 仅移除网址，保留服务器列表 |
| `l4来源列表 [组]` | `l4来源详情` | 列出组名、已加载数量与来源域名 |
| `l4绑定来源 <组> <网址>` | — | 验证来源，绑定或替换已有组的网址，不改列表 |
| `l4预览组 <组>` | — | 按编号统计新增、移除、地址变化，保持列表不变 |
| `l4更新组 <组>` | — | 重新抓取并替换单组列表 |
| `l4诊断 [组]` | `l4运行状态` | 本地查看依赖、缓存、任务和最近查询，附带指定组来源 |
| `l4缓存清理` | — | 清理 A2S、DNS、离线记录、列表快照和图片缓存 |
| `l4导出组 <组>` | `l4exportgroup` | 导出该组的服务器清单（JSON） |
| `l4导出全部组` | `l4exportgroups` | 导出所有组 |

已有手写组时，先用 `l4导出组 云` 备份，再发 `l4绑定来源 云 https://anne.trygek.com/ip.php`，检查变更后发 `l4更新组 云`。预览和实际更新会分别抓取页面。绑定后，`l4刷新组` 和 `l4刷新` 也会更新该组。只想清理缓存请用 `l4缓存清理`。

`云`、`云服` 各自独立，`anne` 是 `云` 的旧别名。`connect` 直接查询给定地址。诊断中最近整组和单服错误是进程级记录，指定组名仅用于附加本地组信息。

## 数据目录

数据目录固定为 `<cwd>/data/nonebot_plugin_l4d2_server/`，由
`services/path_resolver.py` 直接拼接，**不依赖 `nonebot-plugin-localstore`**
（`LOCALSTORE_USE_CWD` 设成什么都不影响）。这样做的原因是 localstore 的
`get_plugin_data_dir()` 会按调用栈反推插件名，本插件以子模块加载时会被算到
`.../services/` 子目录下，与用户预期的 cwd 相对路径不一致。

首次启动时若目标目录为空，会自动从旧位置复制一次（旧目录保留，
供手动确认后删除）：插件根自带的 `data/L4D2/`、
`<cwd>/data/nonebot_plugin_l4d2_server/services/`。

`.env` 里可调的性能 / 行为字段：

```dotenv
# A2S 性能
L4_A2S_CONCURRENCY=8             # 同时最多几台服务器在查（信号量上限）
L4_A2S_TIMEOUT=2.5               # 单次 ainfo / aplayers 超时秒
L4_A2S_CACHE_TTL=25              # 结果缓存秒；0=不缓存

# 组查询快扫（/云 这类整组查询专用）
L4_A2S_PROBE_TIMEOUT=1.0         # 首轮探测超时秒；0=关闭快扫，退回 L4_A2S_TIMEOUT
# connect 和编号查服最多请求 3 次，共用单服超时预算
L4_A2S_PROBE_PASSES=2            # 组查最多两轮，只重试失败的服（旧值 3 按 2 处理）
L4_A2S_PROBE_CONCURRENCY=16      # 探测阶段独立并发，不占用 L4_A2S_CONCURRENCY
L4_A2S_NEGATIVE_TTL=20           # 连不上的服记住这么久并跳过；0=关闭

# 订阅 / 巡检
L4_FAVORITE_CHECK_INTERVAL=300   # 收藏巡检间隔秒；0=关闭后台巡检，只在查服指令时请求
L4_FAVORITE_PLAYER_DELTA=5       # 玩家数变化超过此值才推送
L4_HISTORY_INTERVAL=3600         # 历史记录周期秒；0=关闭（热力图会没有数据）
L4_HISTORY_DEAD_RETRY_MAX=7200   # 离线服最长重试间隔秒，从上面的周期起翻倍封顶；0=不退避
L4_HISTORY_HOT_INTERVAL=300      # 热服加密采样周期秒；0=关闭
L4_HISTORY_HOT_WINDOW=7200       # 只加密采样这段时间内有过玩家的服；0=关闭

# 恢复提醒（群里查离线服时自动登记）
L4_WATCH_INTERVAL=180            # 复查周期秒；0=关闭功能（查离线服不再自动通知）
L4_WATCH_TTL=86400               # 登记有效期秒，超时还没恢复就丢弃；0=不过期
L4_WATCH_MAX=200                 # 名单上限条数，超出丢最早的一条；0=不限

# 工坊
L4_WORKSHOP_CONCURRENCY=3        # 批量下载并发上限（1~8）

# 出图
L4_RENDER_ENGINE=litehtml            # 出图后端：auto / litehtml / playwright（Chromium）
L4_IMAGE_PAGE_SIZE=30            # 普通详情图每页容量（1~200）
L4_COMPACT_PAGE_SIZE=128        # 超过普通页容量自动切双栏，0 恢复原分页
L4_RENDER_TIMEOUT=5             # 单页出图超时秒（两种后端都适用）；超时 / 渲染失败时改用简易图
L4_JPEG_QUALITY=82               # 列表 JPEG 质量（40~95）；调低可减小体积、加快上传
L4_RENDER_CACHE_TTL=15            # 出图结果缓存秒；0=不缓存。开启后相同 HTML 直接复用图片，
                                 # 配合 L4_A2S_CACHE_TTL 可让短时间内的重复查询几乎零耗时
L4_PLAYERS=4                     # 卡片里最多显示几名玩家；减少可缩短卡片、加快出图
L4_NAME_STRIP_PATTERN='^Anne云服#\d+'  # 列表里去掉的服务器名前缀（正则），默认只匹配 Anne 云服：Anne云服#57[普通药役] → [普通药役]；留空不处理

# 屏蔽
L4_BLOCK_KEYWORDS='["广告", "外挂|cheat"]'  # 关键词正则列表（不区分大小写），见下文「屏蔽与关键词」
L4_BLOCK_BUILTIN_WORDS=false     # 启用内置中文敏感词库（约 2100 词，命中的词打码成 *，默认关闭）
```

## 屏蔽与关键词

### 关键词过滤（已实现）

在 `.env` 里用 JSON 列表配置正则，不区分大小写：

```dotenv
L4_BLOCK_KEYWORDS='["广告", "外挂|cheat"]'
```

- **服务器名命中**：整台服务器不出现在 `云` / `云全` / `l4全服` / `l4查找` / `l4查人` / `tj` / `zl` / `kl` 的结果里；`云5`、`connect <ip>` 这类单服查询只回「该服务器已被屏蔽」。
- **玩家名命中**：只隐藏这个玩家（列表卡片、单服查询、查人），服务器照常显示，人数仍按 A2S 上报；`tj` / `zl` / `kl` 的判断仍按真实玩家列表。
- 非法正则会记一条警告并跳过，不影响其它关键词。收藏推送和历史记录不受影响。

过滤在 `services/blocklist.py`，接在 A2S 结果和输出之间。

### 敏感词库（打码）

和上面的关键词不同，敏感词库**只打码不隐藏**：服务器名、玩家名里命中的词替换成 `*`（如 `出售按摩棒` → `出售***`），服务器和玩家照常显示。几千到几万个词的词表难免混着常用词，打码比整台隐藏温和。

- **内置词库**：`.env` 设 `L4_BLOCK_BUILTIN_WORDS=true` 打开。收录 [konsheng/Sensitive-lexicon](https://github.com/konsheng/Sensitive-lexicon)（MIT）的政治、反动、暴恐、涉枪涉爆、色情、贪腐等 8 个分类，约 2100 个词，已删掉和 L4D2 用语、常见昵称冲突的词；来源、删改和没收录的分类见 `nonebot_plugin_l4d2_server/block_words/README.md`。
- **自定义词表**：把 `.txt` 放到 `<data_dir>/block_words/`（启动时自动创建），每行一个词，`#` 开头是注释，由管理员发 `l4刷新` 生效（该指令现需 SUPERUSER）。不管内置词库开没开都会加载。
- 少于 2 个字的词不加载；中文按子串匹配，纯字母数字的词（如 `xjp`）按整词匹配，不会误伤 `SirPlease` 这种英文名；全角字符按半角算。不在线服的占位名「服务器无响应」不打码。

> 同一仓库的 GFW补充词库、零时-Tencent 等大词表包含手枪、冲锋枪、炸弹、电击器、燃烧瓶、嗑药、服务器等 L4D2 常用词，直接放进 `block_words/` 会把正常的服务器名和玩家名打码，建议先删掉这些词再用。

### 其它思路（未实现）

1. **SourceBans 自动同步**：定时拉 SourceBans banlist 落到本地
   `<data_dir>/blocklist.json`。注意 A2S 只返回玩家名，拿不到 SteamID，
   只能按名字匹配被封玩家。
2. **本地 JSON 黑名单**：管理员 `l4黑名单 add <ip>` 写入
   `<data_dir>/blocklist.json`；查询结果按黑名单过滤。
3. **SourceMod HTTP 聊天镜像**：服务器装 SM 插件暴露 HTTP 接口，
   机器人拉聊天记录后正则匹配违规词，命中后通过 RCON 自动 kick。

这几种如要实现，可以复用 `services/blocklist.py` 的过滤入口；
`consts.BLOCKLIST_FILENAME` 已预留给本地黑名单文件。

## [数据结构](./docs/standand.md)

> 服务器组文件存放位置：`<data_dir>/<组名>.json`。
> `<data_dir>` 固定为 `<cwd>/data/nonebot_plugin_l4d2_server/`（见上文「数据目录」）。
> 旧版 `<data_dir>/l4d2/` 子目录与 `<data_dir>/l4d2.json` 单文件
> 都会在启动时自动迁移。

收藏相关数据：

- `<data_dir>/favorites.json` — 收藏条目列表
- `<data_dir>/notify_state.json` — 上次推送状态（避免抖动刷屏）

## env 设置

全部字段定义在 `nonebot_plugin_l4d2_server/config.py` 的 `ConfigModel`，
在 `.env` / `.env.dev` / `.env.prod` 里用 `L4_*` 大写覆盖。上面的「数据目录」
一节有带注释的示例；下面是完整清单。

### 行为开关

| 字段 | 默认 | 说明 |
|---|---|---|
| `L4_ENABLE` | `true` | 关闭后拦截指令，启动时不注册本插件后台任务。修改配置后重启 |
| `L4_IMAGE` | `true` | 关掉后 `l4help` / `云` / `云1` 全部走纯文字 |
| `L4_CONNECT` | `true` | 按编号查服（如 `云1`）成功发送图片后，单独发送可复制的 `connect host:port`，需同时开启 `L4_SHOW_IP` |
| `L4_SHOW_IP` | `true` | 是否展示直连地址。关闭时，编号查服也不会额外发送地址 |
| `L4_PLAYERS` | `4` | 单服卡片最多显示几名玩家 |
| `L4_STYLE` | `"default"` | 组卡片模板，`default` 或 `old` |
| `L4_FONT` | `""` | PIL 字体路径；空则用包内 `render/fonts/loli.ttf`。路径不存在只 warning 回退 |
| `L4_PERMISSION` | `1` | `l4本地上传` / `l4本地改名` / `l4本地删除` / `l4创意工坊` 的最低权限位（1=SUPERUSER … 4=群员） |
| `L4_LOCAL` | `[]` | 本地 L4D2 服务器路径列表（JSON 数组） |
| `L4_MAP_INDEX` | `0` | `L4_LOCAL` 里操作第几个服务器 |

### 查询 / 提醒

| 字段 | 默认 | 说明 |
|---|---|---|
| `L4_WATCH_INTERVAL` | `180` | 恢复提醒复查周期秒；0=关闭。群里查一台离线服时登记，恢复后 @ 当时查询的人 |
| `L4_WATCH_TTL` | `86400` | 登记有效期秒，超时还没恢复就丢弃，避免永久死服占名单；0=不过期 |
| `L4_WATCH_MAX` | `200` | 名单上限条数，超出丢最早一条；0=不限 |

### 出图

| 字段 | 默认 | 说明 |
|---|---|---|
| `L4_RENDER_ENGINE` | `litehtml` | 出图后端：`auto` / `litehtml` / `playwright`；见上文「可选：回退到 Playwright」 |
| `L4_IMAGE_PAGE_SIZE` | `30` | 普通详情图每页容量（1~200） |
| `L4_COMPACT_PAGE_SIZE` | `128` | 按实际显示台数判断。默认 31~128 台用一张双栏图，更多时均匀分页。发送「云43」查玩家详情。设为 0 恢复原分页 |
| `L4_IMAGE_MAX_SERVERS` | `0` | 组内服数超过此值时不出图、只回文字提示；0=不限 |
| `L4_RENDER_TIMEOUT` | `5` | 单页出图超时秒（两种后端都适用），超时改用简易图 |
| `L4_JPEG_QUALITY` | `82` | 列表 JPEG 质量（40~95） |
| `L4_RENDER_CACHE_TTL` | `15` | 出图结果缓存秒；0=不缓存 |
| `L4_NAME_STRIP_PATTERN` | `'^Anne云服#\d+'` | 列表里去掉的服务器名前缀（正则），留空不处理 |

### 屏蔽

| 字段 | 默认 | 说明 |
|---|---|---|
| `L4_BLOCK_KEYWORDS` | `[]` | 关键词正则列表，命中的服务器整台隐藏、玩家只隐藏本人 |
| `L4_BLOCK_BUILTIN_WORDS` | `false` | 启用内置中文敏感词库（约 2100 词，只打码不隐藏） |

### 性能 / 巡检

内置默认值适用于 4 核 4 GB 的 Linux 单进程实例，见 [推荐配置](docs/l4.env.example)。已有环境变量会覆盖默认值，调整后请重启 Bot。整组探测并发 16，单服和巡检并发 8。状态缓存 25 秒，离线记录 20 秒，图片缓存 15 秒。图片缓存命中要求页面内容一致。

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `L4_SINGLE_DNS_TIMEOUT` | 6 | 单服查询和后台预解析每次最多等待系统解析的秒数，失败再试一次，成功立即返回 |
| `L4_DNS_TIMEOUT` / `L4_DNS_TTL` | 1.5 / 600 | 整组 DNS 单次超时和通用正缓存秒数。启动时及每 5 分钟按域名预解析，TTL 为 0 时关闭预热和历史地址缓存 |
| `L4_GROUP_TIMEOUT` | 10 | 整组网络查询的总秒数 |
| `L4_LIST_PLAYER_LIMIT` | 50 | 超过此规模时列表省略玩家名单 |
| `L4_STALE_TTL` | 90 | 单服和整组查询失败时可用的快照秒数，0 关闭 |
| `L4_WARM_GROUPS` / `L4_WARM_INTERVAL` | `[]` / 30 | 预热组名列表与周期秒数，例如 `["云"]` |
| `L4_SIMPLE_LIST` | false | 启用后直接使用 PIL 简易列表 |


见上文「数据目录」里的 dotenv 示例，共 10 项：`L4_A2S_CONCURRENCY`、
`L4_A2S_TIMEOUT`、`L4_A2S_CACHE_TTL`、`L4_A2S_PROBE_TIMEOUT`、
`L4_A2S_PROBE_PASSES`、`L4_A2S_PROBE_CONCURRENCY`、`L4_A2S_NEGATIVE_TTL`、
`L4_FAVORITE_CHECK_INTERVAL`、`L4_FAVORITE_PLAYER_DELTA`、
`L4_WORKSHOP_CONCURRENCY`；以及历史记录的 5 项 `L4_HISTORY_INTERVAL`、
`L4_HISTORY_RETENTION_DAYS`（默认 `30`，每天 04:00 清理更早的记录）、
`L4_HISTORY_DEAD_RETRY_MAX`、`L4_HISTORY_HOT_INTERVAL`、`L4_HISTORY_HOT_WINDOW`；
恢复提醒的 3 项 `L4_WATCH_INTERVAL`、`L4_WATCH_TTL`、`L4_WATCH_MAX`
（见上一节表格）。

## 和 0.x.x 更改部分

- **服务器组指令（`云`、`云1` 等）规则层拒绝未知后缀**：之前输入 `云云` 会被解析为「组 `云` + args=`云`」然后静默退出，现在直接在 nonebot 规则层拒绝，不会进入 handler，也不会被本插件拦截后续处理。`云1` / `云12` 仍正常触发单服查询；
- **单服务器卡（`云1`）长内容自动换行**：服务器名、地图名、connect IP 等超出 380px 卡片宽度时，会按像素宽度自动换行展示，图片高度随行数自动撑高；
- **服务器列表（`云`）地图名溢出处理**：`.map-name` CSS 增加 `text-overflow: ellipsis`，超长地图名以省略号截断，不再撑破卡片；
- **查服背景图按渲染类型拆分目录**（后续调整）：`/云`（服务器列表）从 `<data_dir>/custom_backgrounds/` 根目录的所有图片中随机抽一张，目录为空时使用浅色主题底色；`/云1`（单服务器卡）使用与帮助图一致的主题。详见「自定义服务器列表背景图片」；
- **数据路径统一由 `services/path_resolver.py` 决定**：组文件、sb_pages、自定义背景图、迁移脚本都从 `<cwd>/data/nonebot_plugin_l4d2_server/` 派生，不再各自写死相对路径。`l4_path` 配置项已移除（设了也不生效）。

### 本地地图和已配置的服务器操作

- 用 `l4本地上传` 后，同一用户在原会话中于 120 秒内发送文件或 HTTP(S) 直链。OneBot V11 群文件支持 `group_upload` 通知。通知未附下载地址时需要协议端支持 `get_group_file_url`。私聊无法取得文件地址时请改发直链。
- `l4本地地图` 分页显示文件名，发送图片失败后改用文字。地图序号在各页连续。
- 已配置 `crestart` 或 `cstop` 的服务器可由超级用户使用 `l4重启 黑龙 1` 或 `l4停止 黑龙 1`，组名与编号间需要空格。仅在确认目标与预览内容正确时于 60 秒内发送 `l4确认`。操作使用机器人进程的系统权限，配置中不要包含密码。

## 1.6.0 更新说明

- 单服和整组查询失败时可显示带时间标记的旧状态，旧快照不参与推荐和提醒。无响应不能证明服务器已经关闭。
- 快扫根据首轮失败比例和延迟降低并发，成功率恢复后逐步提高，上限沿用 `L4_A2S_PROBE_CONCURRENCY`。逐服统计保存在内存中，重启清空。
- 大组自动双栏显示，新增筛选、推荐、地图别名和一次性找人提醒。单服详情突出人数、玩家编号和在线时长。`l4蹲位` 与 `l4等位` 共用订阅。

## 1.5.0 更新说明

- `云1` 等编号查服先发送详情图，再单独发送直连文字，长按即可复制。纯文字模式只显示一次地址。

- 组查询默认共享 10 秒网络预算。超过 50 台的列表默认只显示状态和人数，单服和找人仍查询名单。可用 L4_LIST_PLAYER_LIMIT 调整。详见 [Linux 性能测试与调优](docs/linux-4c4g.md)。

- 管理员发送 `l4添加组 云 https://anne.trygek.com/` 即可导入 Anne 官网 IP 页。每个编号仅保留默认主入口，忽略中转和运营商备选线路。使用 `云57` 查询官网 #57，`l4刷新组` 同步最新列表。

- `l4all 2` 查看全服统计第 2 页，包括无响应的服务器。单组查询失败时会保留其他组的结果。
- `l4find 云 玩家名 -p 2` 列出匹配的服务器。省略组名可跨组查找，`--text` 强制使用文字。只有一台匹配且所有查询均有响应时，默认沿用单服详情。每页条数由 `L4_TEXT_PAGE_SIZE` 控制，默认 15，可设 1～100。
- `l4本地删除 1` 会显示服务器、地图名和大小。60 秒内回复 `确认删除` 才会删除。期间文件或序号变化会取消操作。
- 上传支持 VPK、ZIP、RAR、7z。RAR 和 7z 需要系统 PATH 中有支持对应格式的 7-Zip 命令。安装跳过同名文件，解包只取 VPK。
- 首次启动会尝试导入旧版 `data/L4D2` 下的手写服组和来源缓存。已有同名手写组不会自动绑定到新来源。修改来源前先抓取数据，写入中断后会在启动时恢复。请让单个机器人进程管理同一数据目录。

## v1.4.2 相对 v1.4.1 的变化

- **安全修复**：`l4删除组` / `l4删除页` / `l4导出组` / `l4添加组` / `l4刷新组`
  等服务器组维护指令补上 **SUPERUSER** 鉴权（此前任意群成员都能删掉整个组）。
- **修复管理指令全部失效**：部署方 `.env` 里的 `SUPERUSER=[...]`（单数）是错的，
  NoneBot 2.x 只认 `SUPERUSERS`（复数，且 QQ 号要写成字符串）。配置拼写修正后，
  原先依赖 `permission=SUPERUSER` 的指令才真正生效；历史查询类指令改为全员可用。
- **查询提速**：整组查询（如 `/云`）改两轮短超时快扫 + 离线负缓存，67 台组冷查询
  5.7-7.7s → 2.2-2.6s；`tj` / `zl` / `kl` 筛选改整组一次批量查询。
- **出图修复**：查服列表背景不再横向平铺成三份；fontconfig 字体配置随包发布，
  中英数字体统一；出图栈改用 nonebot-plugin-htmlkit（litehtml），不再需要 Playwright。
  服务器需要 glibc ≥ 2.34 并装好中文字体（如 `fonts-noto-cjk`）。
- **历史数据新用途**：`l4趋势 <组> [天数]` 画整组在线人数折线图，
  `l4热力图 <组> [天数]` 输出 7×24 色块热力图（均为 PIL 图片），
  `l4热门地图 [组] [天数]` 按组内地图使用热度排行。
- **服务器恢复提醒**：群里查一台离线服会登记，默认每 3 分钟复查，恢复后 @ 当时
  查询的人（只提醒恢复，不做掉线告警）。可用 `L4_WATCH_INTERVAL` / `L4_WATCH_TTL`
  / `L4_WATCH_MAX` 调整。
- **历史巡检优化**：周期默认 300s → 3600s，离线服指数退避，有人的服额外加密采样
  （`L4_HISTORY_HOT_INTERVAL`），热力图有人时段每小时 12 个样本。

## v1.4.0 相对 v1.3.x 的变化

- **数据目录**：固定为 `<cwd>/data/nonebot_plugin_l4d2_server/`，由
  `services/path_resolver.py` 直接拼接，不依赖 `nonebot-plugin-localstore`
  （v1.4.0 曾有 `L4_USE_LOCALSTORE` / `L4_LOCALSTORE_SUBDIR`，现已移除）。
- **A2S 性能**：批量查询加 `asyncio.Semaphore` 上限
  （`l4_a2s_concurrency`），单次超时可配（`l4_a2s_timeout`），
  结果缓存 `l4_a2s_cache_ttl` 秒（deepcopy 防止下游 mutate）；
  SourceBans `refresh_all_pages` 改并发。
- **收藏 / 订阅**：新增 `l4收藏` / `l4取关` / `l4收藏列表` /
  `l4通知目标`；scheduler 周期巡检（`l4_favorite_check_interval`），
  上线 / 离线 / 玩家数突变时按群推送。
- **单服 CRUD**：新增 `l4添加服务器` / `l4删除服务器` / `l4修改服务器` /
  `l4查看组`，ID 稳定不再重排。
- **创意工坊批量**：`l4创意工坊 123,456 789` 并发下载
  （`l4_workshop_concurrency`），流式写入 + 进度回报。
- **`tj` / `zl` / `kl` 注册时序 bug**：改为在 `_on_startup` 内调用
  `register_picker_handlers()`，避免导入时 `registry.commands` 还没填。
- **统一异常类型**：`services/errors.py` 提供 `L4Error` / `L4ServerUnreachableError` /
  `L4TimeoutError` / `L4InvalidInputError` / `L4NotFoundError` / `L4HTTPError`，
  后续 handler 收敛 `except L4Error`。
- **`http_helpers.save_url_to_file` dead code** 修复；
  新增 `stream_download` 流式下载接口。
- **`http_helpers.STREAM_CHUNK_SIZE` / `STREAM_TIMEOUT`** 新常量。

## 其他

- anne 部分，已移植到[这里](https://github.com/Agnes4m/L4D2UID),通过 core 插件调用
- 如果您有发现 BUG 或者更好的建议，欢迎提 Issue & Pr
- 如果本插件对你有帮助，不要忘了点个 Star~
- 本项目仅供学习使用，请勿用于商业用途
- [更新日志](./docs/update.md)
- [GPL-3.0 License](https://github.com/Agnes4m/nonebot_plugin_l4d2_server/blob/main/LICENSE) ©[@Agnes4m](https://github.com/Agnes4m)

## 🌐 感谢

- [nonebot2](https://github.com/nonebot/nonebot2)- 聊天机器人的基础框架
- [饼干](https://github.com/lgc2333) - 指导 nonebot2 框架的函数使用
- [wuyi](https://github.com/KimigaiiWuyi/) - 指导 pil 作图

- 感谢以下服主大力支持
  - Michaela's | 机器人功能测试反馈
  - 东 | 提供 docker 部署方法等建议 | [电信服 anne 游戏群](http://qm.qq.com/cgi-bin/qm/qr?_wv=1027&k=6i7r5aJ7Jyg0ejby4rt9GWmFRF53nV1K&authKey=ekMsWepBZPL26%2BfJAG%2F95JD0fhvH39%2BIGVyKOvNlXVDbpIclJlly4kXqukL7JhWR&noverify=0&group_code=883237206)
  - 迷茫 | 催命更新 byd
  - ArcPav | 积极反馈 bug，提供改进思路

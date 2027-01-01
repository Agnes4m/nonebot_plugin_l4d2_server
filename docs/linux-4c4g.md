# L4D2 1.5.0 本地测试版 · Linux 4 核 4 GB

目标是分开测量查服、出图和 OneBot 发送时间。10 秒是单个服组的网络查询预算。图片生成、消息发送、事件循环被阻塞的时间都可能使端到端耗时更长。

## 1. 先在独立环境验证

在 Linux 上解压测试包，进入含有 wheel、l4_bench.py 和 SHA256SUMS 的目录。用和机器人相同的 Python 小版本测试，示例用 3.11。创建独立目录，不会替换正在运行的机器人。安装需要可用的软件源。

```bash
sha256sum -c SHA256SUMS
uv venv --python 3.11 .venv-check
uv pip install --python .venv-check/bin/python -c constraints.txt ./nonebot_plugin_l4d2_server-1.5.0-py3-none-any.whl
uv pip check --python .venv-check/bin/python
for mode in text pil litehtml; do
    .venv-check/bin/python l4_bench.py --mode "$mode" || break
done
```

脚本在临时工作目录运行，模拟 128 台有人的服务器，3 个域名共 72 个端口，其余为直接 IP，模拟 DNS 50 ms、单次状态响应 40 ms。它实际调用插件的分页和渲染逻辑，不连接游戏服、QQ 或生产数据库。每个模式的 cold 和 warm 分别显示首条和整组内容生成时间、条数、字节数及累计调用次数。默认期望两次共 3 次解析、128 次状态、0 次玩家查询。注意 litehtml 日志中的 simple=1 表示该页已回退到 PIL。

### 旧测试环境的 Alconna 导入错误

如果运行三个模式都在 BasePattern 报 Too few arguments，说明插件还没完成导入。在原测试目录执行下列命令，不需要改动正式机器人。若镜像缺少这些版本，可在安装命令中指定 --default-index https://pypi.org/simple 后重试。

```bash
uv pip install --python .venv-check/bin/python "nonebot-plugin-alconna==0.62.1" "arclet-alconna==1.8.44" "nepattern==0.7.8"
uv pip check --python .venv-check/bin/python
.venv-check/bin/python l4_bench.py --mode text
```

## 2. 测试机器人与配置

先选测试群或维护窗口，用原有部署方式停测试实例。保留原环境、配置、锁文件与停机时复制的 data 目录，避免两个实例共用数据。使用独立工作目录和测试机器人凭据。不要把凭据放入测试包或日志。使用 uv 管理的测试机器人，在其项目根目录执行以下命令，将路径换成解压后的实际目录。

```bash
uv add /path/to/nonebot_plugin_l4d2_server-1.5.0-py3-none-any.whl
uv run --locked python -c "from importlib.metadata import version;from importlib.util import find_spec;print(version('nonebot-plugin-l4d2-server'),find_spec('nonebot_plugin_l4d2_server').origin)"
```

如果原来用了可编辑路径，先在测试项目里检查 tool.uv.sources 和插件自动扫描目录，确保只加载一份。启动仍沿用原来的工作目录和 OneBot 配置。确认加载的是上面安装的 wheel，日志中出现 batch= 和 a2s_ms=。只有版本号无法区分同为 1.5.0 的不同本地构建。

以下是插件的内置默认值。新实例无需重复填写。已有配置会覆盖默认值，请核对实际生效的环境文件，避免重复键，修改后重启。无需改动内核、DNS 服务器或防火墙。

```dotenv
L4_A2S_CONCURRENCY=8
L4_DNS_TIMEOUT=1.5
L4_DNS_TTL=600
L4_GROUP_TIMEOUT=10
L4_A2S_PROBE_CONCURRENCY=16
L4_A2S_PROBE_TIMEOUT=1.0
L4_A2S_PROBE_PASSES=2
L4_A2S_TIMEOUT=2.5
L4_A2S_CACHE_TTL=25
L4_A2S_NEGATIVE_TTL=20
L4_LIST_PLAYER_LIMIT=50
L4_STALE_TTL=90
L4_IMAGE=true
L4_IMAGE_PAGE_SIZE=30
L4_JPEG_QUALITY=82
L4_RENDER_ENGINE=litehtml
L4_RENDER_TIMEOUT=5
L4_RENDER_CACHE_TTL=15
L4_SIMPLE_LIST=false
L4_WARM_GROUPS=[]
L4_WARM_INTERVAL=30
```

若测试实例没有云组，管理员发送 `l4添加组 云 https://anne.trygek.com/`，已有则直接测试。指令前缀按机器人配置添加。不要在测量期间刷新服组，以免清空缓存。

## 3. 实测流程

1. 重启后首次发 `云`，看到第一张后再等整组发完。记录首条、最后一条耗时和有响应台数。5 秒后再发一次，观察 cache。等待 35 秒再发，比较状态缓存过期后的耗时。每种模式至少做 3 轮，比较中位数和最慢值，同时保留在线数。
2. 管理员发送 `l4图片 关闭` 后测文字，再用 `l4图片 开启` 恢复。依次验证 `云全`、`云57`、`l4find 云 玩家名 --text`。后两者需要玩家详情，耗时与普通列表分开记录。
3. 通过 systemd 运行时，将下面的服务名换成实际名称。容器部署使用容器日志并在同一容器内观察资源。现场记录群里实际收到消息的时间，send_ms 是接口返回耗时。

```bash
journalctl -u your-bot.service --since "10 minutes ago" --no-pager | grep -F '[l4]'
free -h
vmstat 1 15
```

| 观察结果 | 下一步，只改一项后复测 |
| --- | --- |
| dns_ms 接近 1500 或 failed 大于 0 | 对照冷、热请求和同一容器的解析服务日志。检查解析器是否可用，不长期写死动态域名地址。 |
| probe_ms 占大头、deadline=1 或 unfinished 大于 0 | 把并发从 16 调到 12，对照耗时和在线数。若排队更多且在线数下降，恢复 16。分两轮仍不足时单独把预算调至 12 秒。 |
| negative 很大且实际仍有服务器在线 | 暂时把负缓存改到 5 秒复测，观察离线误判。deadline 取消的请求不会写负缓存。 |
| players_ms 很长 | 普通大组检查 detail=0。小组也要关闭玩家名单可设 L4_LIST_PLAYER_LIMIT=0。单服与找人仍查名单。 |
| render_ms 很高、simple=1 或 vmstat 的 si/so 持续非零 | 设置 L4_SIMPLE_LIST=true 直接使用 PIL。对比第一张和总耗时，必要时将每页改为 20，同时关注消息数。 |
| send_ms 很长 | 对照每页 bytes，检查 OneBot 端日志和上传带宽。先用 PIL 对照。若返回很快而群内到达晚，继续检查适配器到 QQ 的发送链路。 |

## 4. 开启预热与验收

当正常查询的在线数量稳定后，可将 L4_WARM_GROUPS 改为 `["云"]`。保留间隔 30 秒、状态缓存 25 秒，重启并等待首个调度周期。预热仅查状态，不出图、不发消息，不保证所有时刻命中。低频群建议保持关闭。每个进程都会独立调度，避免多实例重复预热。

验收目标为普通云组第一条消息在热缓存时 3 秒内、冷查询时 15 秒内返回，同时在线数量与同期基线相近。整组无响应时，允许显示标注时间的上次列表，默认保留 90 秒，设 L4_STALE_TTL=0 关闭。回退结果不能当作实时数据计入验收。出现结果明显缺失、持续超时或内存压力时，先关预热，再切回旧环境、原始配置和配套数据副本。


## 5. 立即回复无响应时

1. 超级用户发 `l4诊断 云`，核对进程中的版本、来源域名、已加载数量和上一次错误。
2. 发 `l4缓存清理`，再查一次 `云1`。查看后台的「A2S 单服超时/失败」及毫秒耗时。
3. 若单服正常而整组失败，比较 `l4来源列表`、`l4预览组 云` 和整组日志里的 DNS、缓存、超时记录。预览只读取来源，不会覆盖原列表。
4. 把测试包的 l4_check_a2s.py（源码中位于 tools 目录）放到实际 Bot 的工作目录，执行 `.venv/bin/python l4_check_a2s.py`。它只访问本机 UDP 回环，验证库和事件循环，无法判断外网 UDP 是否正常。

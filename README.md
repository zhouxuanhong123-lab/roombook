# RoomBook · 教室预约

学生社团在同一天可能同时借用一间教室。RoomBook 让使用者选教室、填活动名称和起止时间，立即知道预约能否成立。首页会列出当天的安排，并按教室汇总已预约分钟数。界面和答辩示例使用中文。

## 第一次运行

Windows 上安装带 Python Launcher 的 Python 3.12，解压整个项目，双击 `Launch.cmd`。首次启动会下载依赖并打开浏览器。窗口保持打开，按 Ctrl+C 一起关闭三个进程。使用当前交付电脑时，也可以直接使用项目文件夹旁的“启动教室预约.cmd”，它会使用已准备好的运行环境。

1. 选择今天，在 A101 填写“Python 学习小组”，预约 09:00–10:00。
2. 保持同一天、同一教室，尝试 09:30–10:30。界面会提示时段冲突，原记录仍在。
3. 改为 10:00–11:00 再提交。两场活动可以首尾相接，图中的 A101 总时长应为 120 分钟。

手动启动时，在项目根目录执行以下命令。Windows 的虚拟环境激活命令适用于 cmd。

```bat
py -3.12 -m venv venv
venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python start.py --open
```

本地前端默认在 http://127.0.0.1:8501 ，接口文档在 http://127.0.0.1:8000/docs 。也可在三个已激活虚拟环境的终端分别运行 `python -m uvicorn backend.main:app --reload`、`python -m streamlit run frontend/app.py` 和 `python -m maintenance.controller monitor`。所有端口可在配置中调整。

首次启动会在当前目录建立 SQLite 数据库。安装 Python 即有 SQLite，依赖清单包含 PostgreSQL 的 psycopg 二进制驱动。云端数据库由 Neon 提供。本项目使用 Python 导出和恢复数据，无需安装额外的备份命令。可复制 `.env.example` 为 `.env` 调整配置。API 地址必须与实际启动端口一致。

## 数据流和规则

`frontend/app.py → POST /bookings → BookingService.reserve → overlaps → SQLAlchemy → 数据库 → JSON 响应 → 网页`。前端另外发起查询，刷新表格和图表。初始库为空，正式数据来自使用者填写的预约。运行中的应用可通过 `python demo.py` 加入三条当天的合成演示记录。示例均为虚构活动，测试使用固定日期。演示环境只录入虚构数据。

三间教室为 A101、A102、B201。每条预约包含 UUID、日期、教室、活动和两个整数分钟值，例如 09:00 对应 540。只在同一天、同一教室比较两个时段。新预约开始早于旧预约结束，且旧预约开始早于新预约结束，即为冲突。结束时刻可以等于下一场的开始时刻。支持同一天内的预约，最晚结束值为 1440，即次日零点；表单可按分钟选择当天的钟点。未实现跨日预约、周期预约或用户身份管理。

| 方法及路径 | 操作 | 主要结果 |
| --- | --- | --- |
| GET /bookings | 列出预约，支持 day 和 room 两个筛选参数 | 200，空结果为 [] |
| POST /bookings | 新增预约 | 201；冲突 409；格式错误 422；维护中 503 |
| GET /bookings/{id} | 按 UUID 查询预约 | 200；不存在 404 |

## 代码和设计取舍

- **过程式**。维护控制器中的 `replace` 把预检、备份、创建、恢复、切换、验证串为一个流程。磁盘状态记录上一个已确认步骤，便于中断后继续。
- **函数式**。`backend/domain.py` 的 `overlaps` 仅依赖四个时间值，同样输入给出同样结果。它不读取数据库，也不改动传入值。
- **面向对象**。`BookingService` 持有一次请求的数据库会话，在同一事务内完成加锁、查询冲突和保存预约。API 层将领域异常转换为适当的 HTTP 响应。

**决策一：时段表示。** 固定小时格会拒绝 09:15 开始的活动。使用分钟整数和左闭右开区间，可以处理任意整分钟，并避免相邻课程冲突。这里把时间解释为校园当天的课表时间，未处理跨时区与夏令时重复时刻。

**决策二：防止并发冲突。** 若两名用户先后查到“空闲”再同时插入，两条冲突预约都可能成功。当前设计在检查之前更新单行写锁，数据库把写入串行化，维护时也用同一把锁等待在途写入结束。这个方案适合三间教室，预约量变大后，单行锁会成为瓶颈。

**决策三：保留旧实例。** 云端演练使用支持同时容纳源项目和目标项目的 Neon 免费组织。新项目有独立的供应商 ID。这样能在切换完成前保留源库，但需要一个空余项目名额。旧库会保持停写，控制器不会删除它。

## 测试及调试证据

运行 `python -m pytest -q`。测试在临时目录创建 SQLite 文件，自动准备表结构。提供商请求由模拟响应替代。集成测试通过 FastAPI、真实处理逻辑和 ORM 检查 HTTP 状态码、返回内容及实际持久化记录。另有并发预约、网页表单、备份损坏、限流、受控写入及创建中断重跑测试。

最终本地验收通过 25 个测试用例，其中两项回归测试覆盖真实演练中观察到的空分页和直连端点选择。另单独启动前端、后端和监控进程，通过网页表单新增、重复提交，分别观察到 HTTP 201 和 409；重启后端后读到相同的预约和 ID。

CI 使用 `.github/workflows/tests.yml`，对 push 和 pull request 运行同一套测试。故障演示在独立分支进行：把区间比较的第一个“小于”改成“小于等于”，先运行原有测试，观察相邻时段被误判，再恢复严格小于并运行同一测试。仅把 main 分支连接到云端。GitHub 上已验证 [故障提交的失败运行](https://github.com/zhouxuanhong123-lab/roombook/actions/runs/47828734759)、[修复提交的成功运行](https://github.com/zhouxuanhong123-lab/roombook/actions/runs/47828952332) 和 [正式版的成功运行](https://github.com/zhouxuanhong123-lab/roombook/actions/runs/47828734911)。

## 云端部署

本地仓库保留了演示分支 `ci-demo` 和故障提交标签 `demo-red`。故障提交实际运行结果为 2 项失败、21 项通过，失败项为相邻时段单元测试和 API 集成测试（预期 201，实际 409）。修复提交同一套测试 23 项通过。本次演练先推送 main，再执行 `git push origin demo-red:refs/heads/ci-demo`。该次 CI 在 pytest 步骤失败后执行 `git push origin ci-demo:ci-demo`，修复运行通过。演示分支已推送到 GitHub；源码压缩包仅含 main 的项目文件。

1. 将仓库推送到 GitHub，保持文件布局和隐藏目录。创建专用 Neon 免费组织或使用已有的专用免费组织，在与目标相同的区域创建 PostgreSQL 17 项目，保留默认数据库 `neondb` 和角色 `neondb_owner`。复制默认读写端点的直连 URI，保留 TLS 参数。
2. 在 Render 将本仓库的 main 分支作为 Blueprint 导入，配置 `DATABASE_URL` 为该 URI。仓库的 `render.yaml` 已写好免费 Web 服务、构建和启动命令。确认 URL 上的 `/bookings` 返回 JSON 列表。Render 重启时从云数据库读取原有数据。
3. 在 Streamlit Community Cloud 选择同一仓库、main 分支、Python 3.12 和入口 `frontend/app.py`。在应用 Secrets 添加顶层设置 `API_BASE_URL = "https://实际服务名.onrender.com"`。部署后从页面新增一条虚构预约并验证。首次唤醒可能需要等待。
4. 公开演示使用以下入口。[GitHub 项目仓库](https://github.com/zhouxuanhong123-lab/roombook) · [Streamlit 预约页面](https://roombook-course-zhx.streamlit.app) · [Render API 文档](https://roombook-course-api.onrender.com/docs)。在网页选择 2026-12-07 可看到验收当天的合成预约。

## 维护与恢复

维护运行在本机，使用独立且可持久保存的 `STATE_DIR`。限制该目录仅维护人员可读写。真实密钥只放在本地环境或云端 Secrets。控制器没有公开的维护接口。后端没有后台写任务，写入只经过事务锁。定时检查只读；启动应用本身不会授权替换。

准备专用免费 Neon 组织、拥有创建项目权限的组织密钥，以及可读取服务、单独更新环境变量和触发部署的 Render 密钥。在本机 `.env` 设置组织、源项目、目标区域、PostgreSQL 版本、Render 工作区和服务 ID；在供应商控制台核实免费套餐实际项目上限，填入 `NEON_PROJECT_LIMIT`。授权对象是这一个源项目和后端。若配额只能容纳一个项目，这条保留旧实例的路径会停止。备份、清单、状态文件和日志不可放入临时目录、被替换的数据库或 Render 文件系统。

1. `python -m maintenance.controller monitor` 以 `CHECK_SECONDS` 为间隔异步查询供应商端点状态和可用的到期信息。也可运行 `python -m maintenance.controller check` 做一次检查。用 `python -c "import uuid; print(uuid.uuid4())"` 生成此次唯一的运行号。
2. 在维护时间运行 `python -m maintenance.controller replace --source 源项目ID --service Render服务ID --run 运行号`。命令的资源参数代表本次授权。控制器核对组织、免费套餐、配额、区域、数据库版本及现有连接。它暂停写入、在锁内导出最终记录，然后向 Neon 申请新项目。
3. JSON 备份记录 UTC 时间、源标识、运行号、版本、完整预约和固定查询的冲突判断，使用 SHA-256 检查意外损坏。目标在空业务表中按有类型的字段重建记录，复核内容和规则。UUID 由应用生成，所以恢复后仍可继续写入。本模型只有一张业务表，没有跨表业务关系。
4. 控制器单独更新 Render 的 `DATABASE_URL`，等待部署完成。它比较 API 返回的全部预约，再向目标库提交一条带唯一 ID 的探针预约，通过部署中的 API 读回它，随后移除探针。正常写入在此期间保持阻塞。成功状态与新实例 ID 落盘后才解锁；监控随之改查新项目。
5. 证据在 `state/maintenance.log`、`state/<运行号>.json`、`state/<运行号>.backup.json` 和 `state/active.json`。提交时摘录同一次运行的状态查询、备份摘要、源和目标 ID、部署 ID、恢复记录数、探针验证和完成状态，先检查脱敏。本次真实演练于 2026-12-07 完成，详见[云端验收记录](evidence/cloud-trial.md)。

**中断后**：保留整个状态目录，用原命令和原运行号重试。读取请求有限次重试；创建结果不确定时按运行号查询对应项目，找不到或有多个匹配会安全停止。部署触发后的响应丢失时，在 Render 核对本次部署 ID，追加 `--deploy-id 部署ID`；如果确认当时没有发起部署，先在该服务手动发起部署，再提供 ID。发生恢复或验证错误时先检查备份、运行记录及供应商状态，修复问题后沿同一运行号继续。已完成的运行号再次执行会直接结束。旧库保留维护锁；对旧库或其他项目的清理需要另行授权。源库已不可用时停止正常替换，另行核准恢复方案，明确已验证备份的 UTC 时间及此后可能缺失的写入。

## 答辩演示（15 分钟）

| 时间 | 操作及讲解 |
| --- | --- |
| 0–4 分钟 | 从首页新增预约，重复提交冲突时段，再提交一个首尾相接的时段。解释图中的分钟数。 |
| 4–7 分钟 | 打开 domain.py、service.py、main.py，以刚才的一次提交说明纯函数、服务对象、事务和 HTTP 409。 |
| 7–11 分钟 | 说明测试如何从 API 验证到数据库。展示 CI 失败与修复记录，以及实际替换演练中的源和目标实例、恢复验证和受控写入。 |
| 11–15 分钟 | 预测把 09:00–10:00 的下一场改为 09:59 开始会怎样，再实际提交检查结果；解释串行写锁的优缺点。 |

## 来源、AI 和范围

代码及合成数据为本项目编写。使用 OpenAI Codex 协助设计、编写、测试和调试，通过自动化测试、网页交互和实际进程重启检查本地行为。外部服务接口参考 [Neon 创建项目](https://neon.com/docs/reference/api/projects/create-project)、[Neon 连接 URI](https://neon.com/docs/reference/api/projects/get-connection-uri)、[Render 单项环境变量更新](https://api-docs.render.com/reference/update-env-var)。选做扩展未申报。三个提交入口和替换记录已列在上文。答辩时由学生本人讲解代码并验证现场改动。


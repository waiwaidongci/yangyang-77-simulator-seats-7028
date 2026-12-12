# 岬训船务·拖轮模拟训练席位周预测

周季节指数平滑预测。核心算法为 **阻尼趋势 Holt–Winters 加法平滑**。业务人员导入固定版本、启动后台计算、核对业务动作，并将复核通过的结果交给执行组。场景、数据字段、业务参数及演示剧本见 [DOMAIN.md](DOMAIN.md)。

## 启动

```sh
cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:18246/api/health
docker compose exec -T backend python -m scripts.seed_demo
```

| 服务 | 职责 |
|---|---|
| gateway · Nginx | 本机 REST API 入口 `http://127.0.0.1:18246` |
| backend · Python 3.12 / FastAPI | 直连 `http://127.0.0.1:19246`，接口定义为 `/api/openapi.json` |
| worker · NumPy / SciPy / scikit-learn | 领取持久化计算单，在隔离进程计算并回写 |
| db · PostgreSQL 16 | 本机直连 `127.0.0.1:17746`，保存数据版本、计算结果、复核与交接 |
| redis · Redis 7 | 排队唤醒、登录限流、进程心跳 |

环境变量见 `.env.example`。数据库与 Redis 使用命名卷。正常停服运行 `docker compose down`；清空本项目演示卷使用 `docker compose down -v`。演示账号为预置的本机测试账号。

| 角色 | 账号 | 密码 | 权限 |
|---|---|---|---|
| analyst | analyst@demo.local | Analyst-2026! | 查看导入版本和结果，创建数据版本与计算 |
| supervisor | supervisor@demo.local | Supervisor-2026! | 查看计算、复核、交接及审计 |
| viewer | viewer@demo.local | Viewer-2026! | 查看复核通过的结果，下载交接清单 |
| team-a | team-a@demo.local | Team-A-2026! | 甲接班组，领取周一机动教练派班 |
| team-b | team-b@demo.local | Team-B-2026! | 乙接班组，领取周一机动教练派班 |

## API 工作流

1. `POST /api/auth/login` 传入 `{"email":"analyst@demo.local","password":"Analyst-2026!"}`，从返回的 `token` 取 Bearer 令牌。
2. `GET /api/project` 获取字段、分组、可选参数与动作。用 `GET /api/datasets` 取演示版本，或向其 POST `{"name":"本班记录","rows":[...]}` 导入。每行含 `key`、`group` 和 `values`，同一版本内记录键唯一。同一批规范化内容复用已有版本。输入版本按规范化 JSON 原文保存，避免跨引擎重新编码浮点值。
3. `POST /api/runs` 发送 `{"dataset_id":1,"settings":{}}`，轮询 `GET /api/runs/{id}`。结果包括 `metrics` 与含 `key`、`action` 的 `items`。直接结果下载为 `GET /api/runs/{id}/results.csv`。
4. 以主管账号登录，`PUT /api/runs/{id}/review` 发送 `{"decision":"approved","note":"已核对留出样本与现场口径"}`。可用 `returned` 打回复核，重跑后再审。
5. `PUT /api/runs/{id}/release` 发送 `{"recipient":"下一班执行组","actions":[]}`。空动作列表表示交接全部，也可以填入结果中的动作代码。在 `GET /api/runs/{id}/release.csv` 下载交接清单，`GET /api/audit` 查询审计。
6. 八个调度席使用同一数据版本和设置时，可分别 `POST /api/runs`，也可一次调用 `POST /api/runs/batch` 提交 `{"dataset_id":1,"settings":{},"count":8}`。八张单各自持久化；相同输入的后续计算复用已验证结果，Worker 仍逐单落库，本地 2380 天×两栈场景的八单从并发发起到全部可读约 110–140ms。
7. 主管复核两张预测单后，甲、乙接班组可用各自账号并发调用 `POST /api/dispatch/claims`。请求体包含 `run_id`、`team_code`（A/B，团队账号可省略）、`idempotency_key` 和可选 `context`；也可用 `Idempotency-Key` 请求头。同一 `(team_code, idempotency_key)` 重试返回原派班单；`dispatch_orders.slot_key` 对 `coach_id:day` 建唯一约束，因此同一天一名机动教练只能有一张有效派往单一栈的派班单。竞争失败返回 409，并在 `existing_order` 中给出胜组、单号和目的栈。可用 `GET /api/dispatch/orders?day=2026-12-14`、`GET /api/dispatch/orders/{order_no}` 或 `GET /api/dispatch/claims/{key}?team_code=A` 查明原单归属。
8. `GET /api/runs/{id}/coach-handoff.csv` 生成加开交接单；`GET /api/runs/{id}/weekly-plan?canonical=true` 返回本周教练分配理由。主管通过既有 `PUT /api/runs/{id}/release` 向 `甲接班组`/`乙接班组` 发布 `actions:["extra_briefing"]` 时，也会进入同一派班竞争和幂等流程；`release.csv` 会附带派班单号、领班组和目的栈。

本地开发可在 `backend/` 创建虚拟环境、安装 `requirements.txt`，设置指向已有数据库和 Redis 的 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`，分别运行 `uvicorn src.main:app --reload` 和 `python -m src.worker`。初次启动由 ORM 建表。业务算法与种子在 `src/domain/`，权限与计算状态枚举在 `src/constants/enums.py`，请求验证在 `src/schemas/` 和 `src/services/validation.py`。路由按数据版本、计算、复核及交接分组。

许可协议见 [LICENSE](LICENSE)。

# 回弹尺 · 乒乓球发球机入台标定

望江乒训站的八人班组要给不同训练组设置固定落点。之前教练把转速和仰角记在胶带上，换机位后参数容易沿用错，失球常被从验收本漏记，换班后也找不到已复测的参数。系统从参考扫档找入台档位，保留每颗复测球并锁定有效预设，接手教练可以复查机位、转速、俯仰和培训班组。球台及机位限制属于模拟场馆，示例落点为合成测量。

## 启动

```sh
cp .env.example .env
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose exec -T backend python -m scripts.seed_demo
```

- 工作台 [localhost:18345](http://localhost:18345)，API [localhost:19345/docs](http://localhost:19345/docs)，MySQL 映射端口 17845。
- 本地修改由 `docker compose up -d --build` 重建。使用 `docker compose logs -f backend worker` 查看任务日志。
- `.env.example` 列出三个端口、Compose 名称、数据库密码、JWT 密钥和启动种子开关。独立环境须换默认凭据。

| 工作席 | 邮箱 | 操作 |
|---|---|---|
| 查看 | viewer@demo.test | 阅读目标、扫档、预设和交接 |
| 操作 | operator@demo.test | 搜索档位、记重复球、登记交接 |
| 负责人 | admin@demo.test | 操作席功能与锁定、退役预设 |

三席演示密码均为 `Demo2026!`。

## 晚间训练交接

1. 17:05 在球台目标板选择 `BS-NEAR 中路控短`，该区距网 48–89 cm，横向 −30–30 cm。
2. 17:10 在发球落点簿核对 150 组、每组两颗的参考扫档。
3. 17:15 在档位配球为「周三青训组」选择中轨、平球，搜索模型建议轮速和俯仰角。
4. 17:20 实测前尝试锁定，系统要求先登记 30 分钟内的三次重复球。
5. 17:23 实测 65/0、66/1、67/42 cm。后者出界，锁定拒绝，草稿给负责人退役。
6. 17:30 重新搜索，登记 66/−2、67.5/1、68/2 cm 三次合格落点，由负责人锁定。
7. 17:35 在教练交接登记「球馆 周教练」，核对训练组、场区、档位与锁定状态。

## 模型与业务约束

随机森林用轮速、俯仰角、机位独热编码和旋转标记预测二维落点。校准组按扫档编号整体拆分，留出 25% 单独计算两个轴的绝对误差。固定训练种子与输入记录后结果可复现。少于 20 组校准档位会阻止拟合。预测时枚举整数控制组合，剔除机位限位、超速和无法到达目标的参数，选择预测落点距离目标中心最近的档位。负责人锁定仍需检查近 30 分钟至少三球、全部在区内且间距不超 14 cm。同组同区只有一个生效预设。

| 内容 | 位置 |
|---|---|
| FastAPI、会话与角色鉴权、请求审计 | `backend/domain.py`、`backend/infra/` |
| 目标区、扫档落点与标定预设 | `backend/migrations/10_bounce.sql` |
| 回归、机位限位、复测规则与交接事务 | `backend/bounce/` |
| 练习单、课时占机与按报名顺序排课 | `backend/bounce/planner.py`、`backend/bounce/scheduling.py`、`backend/migrations/20_planner.sql` |
| Redis worker、演示种子入口 | `backend/worker.py`、`backend/scripts/seed_demo.py` |
| Nginx、原生 HTML/CSS/JS 球台图与五页 | `frontend/` |

## 练球排课规则

球馆只有一台发球机。练球排课页选择日期、课时、机位、出球方式和练球顺序后提交练习单，系统按以下规则排课：

- 同一课时（日期 + 课时）只有一张练习单能占机；占机单的每个落点从已锁定/已交接预设中挑同机位、同出球方式的安全档。
- 多张单同时提交也严格按报名先后（同课时内自增 `seq`）处理；后一张即便先配齐，也要等前一张。
- 前一张有落点打不到（无对应安全档）时，练习单标记为「有区打不到」并按区名上报、跳过占机，后面的单继续排。
- 别的课时互不影响，配齐即可占机。
- 整堂课的挪机次数等于练球顺序中相邻落点的切换次数（连续重复落点不重复挪机），随单保存并在课时板展示。
- 排课中断恢复后仍照原报名顺序；对同一课时重试排课是幂等的，已有占机单不会被重复占机或抢占，步骤表先清后插避免残留。

接口：`GET /planner/slots?date=` 看课时占机板，`POST /planner/orders` 提交练习单并立即排课，`GET /planner/orders/{code}` 查单，`POST /planner/dispatch?date=&period=` 按报名顺序重新排课。

枚举定义在 `backend/bounce/constants.py`、SQL 约束及 `frontend/counter.js`，角色枚举见 `backend/infra/roles.py`、`frontend/session.js`。Docker 栈含前端、API、worker、MySQL 与 Redis，后端和 worker 共用命名产物卷。许可为 MIT，见 `LICENSE`。

# 机器人监控与任务管理系统（RMTMS）

《软件需求分析》课程大作业——面向对象分析、全套 UML 系统建模与可运行原型实现。

> **核心特色**：零第三方 Python 依赖（纯标准库 `http.server` + `sqlite3` + `threading`），领域类、方法签名、枚举值、策略模式及状态机转换规则与课程论文中的 13 张 UML 图严格一一对应。

## 快速运行

```bash
# 1. 运行 Web 监控与任务管理系统（默认端口 8080）
python3 app.py

# 2. 浏览器访问控制台
open http://127.0.0.1:8080

# 3. 运行单元测试与端到端 API 测试
python3 -m unittest discover -s tests -v
```

### 演示账号（默认统一演示密码 `123456`）
| 用户名 | 角色 | 职责说明 |
| :--- | :--- | :--- |
| `operator` | `OPERATOR` | 创建并下发任务、暂停/恢复/取消、紧急急停与人工接管、导出报表 |
| `engineer` | `ENGINEER` | 处理异常告警、低电量回充调度、故障诊断复位 |
| `admin` | `ADMIN` | 管理机器人台账、配置告警阈值与调度规则 |

## 项目结构

```text
rmtms_system/
├── app.py                     # HTTP REST API 与静态前端服务入口
├── rmtms/
│   ├── models/                # 1:1 映射 UML 类图的领域实体与枚举
│   │   ├── enums.py           # RobotStatus / TaskStatus
│   │   ├── user.py            # User / Operator / MaintenanceEngineer / Admin
│   │   ├── robot.py           # Robot / TelemetryRecord
│   │   ├── task.py            # Task / Waypoint
│   │   └── alert.py           # AlertRecord / ControlCommand / OperationLog
│   ├── services/              # 核心业务服务层
│   │   ├── scheduler.py       # IDispatchStrategy / NearestRobotStrategy / TaskScheduler
│   │   ├── telemetry_service.py # 1Hz 遥测模拟与航点导航推进
│   │   ├── alert_service.py   # 阈值检测、60s 去重告警与自动回充联动
│   │   ├── control_service.py # UC003 紧急急停与人工接管
│   │   └── report_service.py  # 日志查询与 CSV 报表导出
│   ├── storage/
│   │   └── database.py        # SQLite 持久化层
│   └── web/                   # 淡彩风格监控大屏前端 (Canvas + REST)
│       ├── index.html
│       ├── styles.css
│       └── app.js
├── tests/
│   └── test_rmtms.py          # 覆盖 UC001~UC003、状态机与 API 的自动化测试
└── docs/
    └── diagrams/              # 13 张高清淡彩 UML 模型图
```

## UML 模型图总览（`docs/diagrams/`）

- **用例建模**：`01_用例图.png`
- **静态建模**：`02_类图.png`
- **动态建模**：
  - 顺序图：`03_顺序图_创建并下发任务.png`、`04_顺序图_实时监控与告警处理.png`、`05_顺序图_紧急急停与人工接管.png`
  - 协作图：`06_协作图_任务自动调度与状态回报.png`、`07_协作图_巡检日志查询与报表导出.png`
  - 状态图：`08_状态图_机器人状态机.png`、`09_状态图_任务状态机.png`
  - 活动图：`10_活动图_任务创建调度与执行流程.png`、`11_活动图_异常告警检测与应急处置流程.png`
- **架构建模**：`12_组件图.png`、`13_部署图.png`

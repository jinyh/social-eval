# SocialEval 部署与当前进展交接

> 最新补充（2026-09-24）：期刊配置、名称管理已完成远端实施；当前结果见文末
> “2026-09-24 期刊配置与名称管理最终完成”及其后的《法学》策略标识修正。
> 以下 8 月总览保留为历史快照。

> 更新时间：2026-08-06（Asia/Taipei）；总览字段已按当日仓库实际刷新，
> 其余叙述为 2026-07-26 交接时点记录。
>
> 用途：供后续 Claude Code/Codex 在不重新猜测上下文的情况下继续本机测试和
> 交大 jCloud 生产部署。

## 1. 当前结论

- 生产化账户安全、数据库迁移、Docker 编排、HTTPS 入口、备份、健康检查、
  保留策略和部署文档已经实现。
- 生产化账户与运维基线提交为 `b88b515`；功能基线 `d8b40a1`
  （五轴已切换 Qwen3.7-Max）。其后至当前 `main` HEAD `902d300` 已推进 26 个提交
  （投稿人注册、投稿工作流、管理员双栏、品牌统一、staging Caddy、匿名化、
  综合意见 prompt 重构、重投链、绕门禁生产操作记录等），均已提交，本机领先
  `origin/main` 7 个提交。
- 本机 `socialeval-test` 已使用新代码完成重建，六个常驻服务均健康。
- 本机测试数据库已迁移到 Alembic `019 (head)`（`016` submitter 注册与工作流、
  `017` 邀请绑定编辑单元、`018` invitation display_name、`019` submission
  resubmission chain）；原命名卷和原测试数据仍在。
- 本机测试邀请公开基址已覆盖为 `https://localhost`；修复前邮件中的
  `http://localhost:5173` 旧链接不会自动改写，须在管理员邀请记录中重新发送。
- 尚未部署到交大 jCloud，也没有推送到远程镜像仓库。
- `docker-compose.test.yml` 已纳入版本管理；它用于复用已有测试命名卷并绕开只适用于
  正式域名的生产启动门禁。不要当成生产配置使用。

## 2. 已实现功能

### 2.1 账户与权限

- 投稿人使用邮箱自助注册，完成邮箱验证后登录；自助注册固定为投稿人，不能指定
  编辑、专家或管理员角色。
- 编辑、专家和管理员继续由管理员邀请，不开放自助注册。
- 投稿人不能调用可指定框架和模型的通用上传接口，只能选择正式启用期刊并使用该
  编辑单元的不可变策略快照投稿。
- 密码摘要改为 Argon2id；旧 PBKDF2 摘要在成功登录后自动升级。
- 用户可修改密码，并选择撤销全部接口密钥。
- 支持忘记密码、邮件重置和管理员强制重置。
- 管理员强制重置后，旧密码、全部旧会话和全部接口密钥立即失效。
- 用户角色变化或账户停用后，旧会话和接口密钥立即失效。
- 保留“至少一名有效管理员”及“有在办责任时禁止停用/换角色”的保护。
- 管理员必须绑定 TOTP 双因素认证；支持一次性恢复码、恢复码重新生成和运维紧急
  重置。
- 邀请和密码重置令牌只以哈希或加密形式落库；邮件提交成功后清除发件箱中的加密
  令牌。
- 接口密钥最长有效 90 天，可在账户设置或管理员后台撤销。

### 2.2 管理界面

- 管理员工作台采用可收缩左侧导航和右侧工作区，分为系统总览、用户与权限、
  期刊与编辑单元、期刊策略、启用验证和模型升级验证。
- “用户与权限”内部采用纵向信息流：全宽用户目录在前，内部成员邀请表单和邀请记录
  依次在后；用户目录不再与邀请表单左右并排。
- 管理员可选择编辑单元和已有期刊策略版本查看；已冻结版本不能原地覆盖，只能基于
  现有版本创建新草稿。
- 账户设置中可修改密码、管理接口密钥、重新生成双因素认证恢复码。
- 管理员可筛选用户、调整角色、停用/恢复、发送密码重置邮件、撤销接口密钥。
- 管理员可查看、重发和撤销邀请。
- 编辑工作台保持“左侧可收缩导航、右侧工作区”的双栏结构；从 768px 浏览器宽度
  开始显示常驻左栏，避免 Retina 笔记本窗口误进入单页移动布局。
- 匿名化人工门禁在“稿件概览”和“处理与决定”中均提供确认入口；按钮明确要求核对
  网页匿名稿无身份信息后才能继续，不能把原稿含姓名本身当作确认依据。
- 新投稿先由确定性规则处理身份字段，再由配置
  `editorial-anonymization-v1` 指定的 GLM-5.2 检测高风险段落并按原文精确替换。
  自动处理成功后流程继续并向责任编辑发送站内通知；模型不确定、片段无法匹配或调用
  失败时安全降级到人工门禁。该用途独立于六维生产模型集。
- 管理员可将编辑单元从“试运行”验证并切换为“正式启用”，也可填写原因后退回
  “试运行”；回退保留历史稿件、评价、决定、验证和审计记录。
- 期刊适配口径和模型选择使用不可变策略版本。管理员维护草稿并登记验证，单元负责人
  在编辑工作台完成学术签署，管理员不能代签；投稿始终绑定创建时的策略快照。
- 激活链接使用 `/activate#token=...`，密码重置链接使用
  `/reset-password#token=...`，令牌不会进入服务器访问日志的 URL 查询部分。
- 投稿人、编辑、专家和管理员的分角色手册见
  [用户手册索引](../user-manuals/README.md)。
- 投稿人只看到正式启用期刊及其公开策略字段；可提交本人稿件、查看可公开进度、
  接收编辑发布的作者结果并申请撤稿。编辑可见投稿人身份，但模型和专家只读取匿名稿。
- 作者结果发布固定到当次选择的公开报告版本；后续生成新报告不会未经编辑再次发布
  就自动对投稿人可见。

### 2.3 生产运维

- `docker-compose.prod.yml` 使用 Caddy 作为唯一公网入口，仅暴露 80/443。
- API、Worker、PostgreSQL、Redis、前端和代理均设置健康检查、资源限制及日志轮转。
- 稿件、数据库和 Caddy 状态绑定到 `SOCIALEVAL_DATA_ROOT` 指向的独立数据盘。
- `deploy/scripts/prepare_data_dirs.sh` 负责创建目录并设置容器 UID/GID。
- `deploy/scripts/backup.sh` 使用 `pg_dump`、`pg_restore --list` 和 Restic 备份。
- 已提供备份、健康检查、保留清理及失败邮件告警的 systemd 单元和定时器。
- 公网只开放 `/api/health/live`；包含数据库、Redis 和存储状态的
  `/api/health/ready` 只允许从容器内部检查。
- 生产启动会拒绝 HTTP、本机域名、默认/占位密钥、未启用管理员双因素认证或邮件
  配置不完整等情况。

### 2.4 编辑预审与模型状态

- 编辑工作台当前按“智能辅助综合摘要在前，五轴在前、六维在后”组织报告。
- 五轴首屏只显示总分，可展开五个轴的分值范围和原文证据；五轴不评价论文质量，
  不与六维加总。
- 六维标准名称为研究创新性、现状洞察度、理论建构力、逻辑连贯性、学术共识度和
  前瞻延展性。
- 编辑看到四个匿名模型的实际分歧；专家先在网页中阅读结构化匿名稿并独立评阅，
  锁定后才能对照模型结果。
- 新候选协议不再按“宽松组/严格组”运行。第二轮中，每个模型匿名参考另外三个模型
  的完整第一轮意见；旧分组只用于复现变更前创建的候选任务。
- 全局稳定模型集仍是 `six-dimension-v1`：GLM-5.1、Qwen3.6-Plus、
  DeepSeek-v4-Pro、Kimi-k2.6。
- 试运行编辑单元的新投稿使用 `six-dimension-v2-candidate`：GLM-5.2、
  Qwen3.7-Max、DeepSeek-v4-Pro、Kimi-k2.6，并采用四模型同级匿名互评。
- 两款升级模型的 24 篇隔离配对已经跑完，但当前框架完整闭环仅完成 1/6。正式启用
  仍需补齐闭环、编辑抽样和单元负责人签署；历史投稿不回写。
- 《交大法学》《学术月刊》的正式校准与启用仍应以本机 `raw/label/` 授权材料、
  冻结样本和最终验证记录为依据，原始材料不得提交 Git 或交给普通连接器。

## 3. 已完成验证

- 后端：`297 passed`（`uv run pytest --cache-clear`，2026-08-06）。
- 前端：前端测试不在本仓库内，需在前端所属仓库核对。
- Ruff、Python 格式、Shell 语法、`uv lock --check`、Compose 配置和 Caddy
  配置验证通过。
- PostgreSQL 临时实例验证：
  `全量升级到 014 → 插入已有邀请数据 → 回退到 013 → 再升级到 014`。
- 策略版本迁移验证：
  `全量升级到 015 → 回退到 014 → 再升级到 015`。
- 投稿人迁移已在保留原测试数据的 PostgreSQL 上完成
  `015 → 016`，迁移容器退出码为 `0`。
- 本地生产 API/前端镜像和 `socialeval-test-*` 测试镜像均构建成功。
- 当前测试环境：
  - `api`：健康；
  - `worker`：健康；
  - `postgres`：健康；
  - `redis`：健康；
  - `frontend`、`proxy`：运行中；
  - `migrate`：退出码 `0`；
  - 内部就绪检查：database、redis、storage 均为 `ok`；
  - 数据库迁移：`019 (head)`。
- 2026-07-26 邀请修复复核：
  - API 与 Worker 的有效 `PUBLIC_BASE_URL` 均为 `https://localhost`；
  - `https://localhost/activate` 返回 `200`；
  - 公网 `/api/health/live` 返回正常；
  - 公网 `/api/health/ready` 按设计返回 `404`，详细就绪状态只供容器内部检查。
- 2026-07-26 合成法学稿端到端冒烟：
  - 62 个工作单元全部完成，模型调用和工作单元失败数均为 0；
  - 六维由 GLM-5.2、Qwen3.7-Max、DeepSeek-v4-Pro、Kimi-k2.6 完成
    6 个维度、两轮同级互评；
  - 该次冒烟运行时五轴仍使用 DeepSeek-v4-Pro、Qwen3.6-Plus；随后已将未来五轴
    任务直接切换为 DeepSeek-v4-Pro、Qwen3.7-Max，历史结果不回写；
  - 综合参考分、五轴、综合意见和内外两类报告均已生成；
  - 由于维度分歧超过门槛，稿件正确进入专家复核，试运行建议保持扣留。
- 本机保留此前测试数据，并新增一篇不含真实个人信息的合成稿用于当前端到端冒烟。
  交接文档不记录未公开稿件题目、正文或逐篇模型输出。

## 4. 本机测试环境

访问地址：

```text
https://localhost
```

本地 Caddy 使用测试证书，命令行检查可使用 `curl -k`。浏览器是否需要手工信任证书
取决于本机证书状态。

测试环境沿用以下外部命名卷：

```text
socialeval-test_postgres_data
socialeval-test_redis_data
socialeval-test_app_data
socialeval-test_caddy_data
socialeval-test_caddy_config
```

不要删除这些卷，也不要使用会清理卷的命令。重建测试环境使用：

```bash
SOCIALEVAL_DATA_ROOT=/tmp/socialeval-test-unused \
docker compose -p socialeval-test \
  --env-file .env.production \
  -f docker-compose.prod.yml \
  -f docker-compose.test.yml \
  up -d --build
```

`SOCIALEVAL_DATA_ROOT` 在这里仅用于满足基础生产 Compose 的插值要求；
`docker-compose.test.yml` 会把所有持久化目标替换为上述已有外部命名卷。

验证命令：

```bash
SOCIALEVAL_DATA_ROOT=/tmp/socialeval-test-unused \
docker compose -p socialeval-test \
  --env-file .env.production \
  -f docker-compose.prod.yml \
  -f docker-compose.test.yml ps

docker exec socialeval-test-api-1 alembic current
curl -kfsS https://localhost/api/health/live
```

测试覆盖文件明确设置 `APP_ENV=development` 和
`SESSION_HTTPS_ONLY=false`，但仍要求管理员双因素认证。它只适用于本机，不得叠加到
jCloud 生产命令中。测试环境使用开发字段加密口径，新产生的双因素认证密钥和短期
令牌不得迁移到生产数据库。

测试覆盖文件还将 API 和 Worker 的公开基址设为 `https://localhost`，确保新邀请与
密码重置邮件指向当前 Docker 入口。修复前已经发送的邮件必须从管理员后台重新发送；
重建容器不会修改旧邮件内容，也不会自动产生外部邮件。

## 5. 当前生产配置状态

本机 `.env.production` 仍是本地测试配置，不能直接上传 jCloud。生产自检目前会
指出以下类别的问题：

- `PUBLIC_BASE_URL` 仍是本机 HTTP 地址；
- `ALLOWED_ORIGINS` 尚未与正式来源对齐；
- 尚未设置独立、至少 32 字符且非占位值的 `FIELD_ENCRYPTION_KEY`。

不要在文档、提交、聊天或日志中写出 `.env.production` 的真实内容。正式环境至少要
重新确认：

```text
APP_DOMAIN
PUBLIC_BASE_URL
ALLOWED_HOSTS
ALLOWED_ORIGINS
SECRET_KEY
FIELD_ENCRYPTION_KEY
POSTGRES_PASSWORD
DATABASE_URL
SOCIALEVAL_DATA_ROOT
SMTP_*
OPERATIONS_ALERT_RECIPIENTS
模型供应商接口密钥
Restic/S3 备份凭据
```

`SECRET_KEY` 与 `FIELD_ENCRYPTION_KEY` 必须独立随机生成。字段加密密钥一经生产使用
不得随意更换，否则已有 TOTP 密钥和待发送安全令牌将无法解密。

## 6. jCloud 下一步

按以下顺序继续：

1. 确认正式域名、DNS、学校 SMTP 账号和发件人地址已经批准。
2. 准备 Ubuntu 主机、独立数据盘、私有 Restic/S3 备份存储及仅允许必要来源的 SSH。
3. 只开放公网 80/443；PostgreSQL 和 Redis 不映射公网端口。
4. 在服务器生成正式 `.env.production`，权限设为 `0600`。
5. 运行 `scripts/check_production_readiness.py`；不得通过测试覆盖文件绕过失败项。
6. 运行 `deploy/scripts/prepare_data_dirs.sh` 初始化独立数据盘目录。
7. 以 commit `d8b40a1` 及其后至当前 HEAD（`902d300`）的提交构建并标记镜像；当前本机
   分支领先 `origin/main` 7 个提交，不能从远端旧 `main` 直接部署。
8. 先启动 PostgreSQL/Redis，再运行 `migrate`，确认 `019 (head)` 后启动其余服务。
9. 创建首个管理员或迁移获批准的账户，首次登录立即绑定双因素认证并离线保存恢复码。
10. 完成投稿人注册与邮箱验证、内部成员邀请与激活、密码重置、角色变化、投稿、
    模型评阅、专家复核、作者结果发布、撤稿、报告和 SMTP 的端到端冒烟。
11. 初始化 Restic，手工完成一次备份和临时数据库恢复演练，再启用 systemd 定时器。
12. 观察 API 5xx、Celery 队列、模型超时、SMTP 失败、磁盘空间和备份新鲜度至少
    24 小时。

生产命令和回滚步骤以
[上线检查清单](launch-checklist.md)及
[备份恢复手册](backup-and-recovery-runbook.md)为准。

## 7. 上线前必须再次确认

- 数据保留默认值目前为：稿件内容 365 天、审计 1095 天。正式上线前应由期刊和学校
  确认该口径是否符合业务、档案和合规要求。
- 外部期刊接入的签名、幂等策略和 MinerU 启用方式尚未冻结，不应在本次 jCloud
  单机部署中擅自扩展。
- `raw/label/`、未发表稿件和真实审稿意见不得进入 Git、普通浏览器连接器、Web
  Search 或未经审计的外部工具。
- 模型调用必须继续经过 `src/evaluation/providers/`；默认并发 3，上限 5。
- 本机测试数据库不得直接当作生产数据库；至少应重新创建正式管理员安全材料和生产
  字段加密口径。
- 上线前需要确认模型供应商对未公开稿件的数据处理条款和学校授权范围。

## 8. Claude Code 接手时的第一组检查

```bash
git status --short
git log -3 --oneline
docker compose ls --all
docker ps -a --filter label=com.docker.compose.project=socialeval-test
uv lock --check
```

然后阅读：

1. 根目录 `AGENTS.md`；
2. 本文档；
3. `docs/deployment/launch-checklist.md`；
4. `docs/deployment/backup-and-recovery-runbook.md`；
5. `docs/editorial/deployment-single-host-docker.md`。

不得在未核对当前卷挂载、目标数据库和备份状态前执行破坏性 Docker、数据库或文件
命令。

## 9. 绕门禁生产操作记录（2026-08-06，用户授权）

为测试投稿人预审路径，用户授权在生产 social（`111.186.57.186`）绕门禁执行以下
操作，事后需走正式门禁补齐：

- 交大法学单元（`00000000-0000-0000-0000-000000000101`）绕门禁切
  `rollout_state=active` + 绑 `active_policy_version_id=b0146939-817d-4c0f-a938-e2f9538a13cf`
  （trial policy v1.1）；该 trial policy `status` 改 `active`、`activated_by=a1aa8f14-...`
  （admin `socialeval@sjtu.edu.cn`）。
- 改 frozen `editorial_policy_versions.snapshot.opinion.synthesis_prompt_template` 两次
  （先去照抄占位，后同步 `fd70907`/`09275a1` 改进 prompt），每次重算 `content_sha256`
  （`policy_from_version` 校验通过）。
- `synthesis_model` 留空 → 综合意见用 `providers[0]=glm-5.2`（用户要求 glm-5.2）。
- 候选集（`six-dimension-v2-candidate` glm-5.2/qwen3.7-max）随单元启用进入生产评审
  （候选集验证闭环 1/6，未达转正门禁）。
- 部署链：工作线一 `732d902`/`e71148b` → `fd70907`/`a3eafc3` → `09275a1`/`136586e`。
- 回滚锚点：`backup-20260806-v2/v3/v4` 镜像 tag + 各 merge commit
  （`git reset --hard <commit>` + `docker tag backup→latest` + `up -d`）。
- 综合意见示例：投稿 `8440e9c8` 有 glm-5.2 真实综合意见（法言法语、7 条改进、
  modification 字符串前缀【必改】/【可选】）。

遗留：

- 候选集转正门禁未完成（编辑抽样 + unit_admin 签署 + 验证闭环 1/6→达标）。
- yaml `synthesis_model=qwen3.7-max-2026-06-08` 与生产实际 glm-5.2 不一致，
  建议改 yaml 为空或 glm-5.2。
- 正式启用门禁（`validation_run` + unit_admin 签署 + `set_rollout_state`）需补齐
  后才能合规。

## 附录：根级指令迁入的交接快照

以下记录于 2026-09-08 从 `AGENTS.md` 迁入，核对日期仍为原文所述日期；本次仅归并位置，未重新运行部署或业务验证。

## 2026-07-26 Claude Code / jCloud 接手快照

> 最近一次核对：2026-08-06。下述操作性指标已按当日仓库实际刷新；其余叙述
> 为交接时点记录，部署前仍须以
> [部署与当前进展交接](CURRENT-HANDOFF.md)和实际命令重新核对。

- 功能基线 `d8b40a1`；其后至当前 `main` HEAD `902d300` 已推进 26 个提交
  （投稿人注册、投稿工作流、管理员双栏、品牌统一、staging Caddy、匿名化、
  综合意见 prompt 重构、重投链、绕门禁生产操作记录等），均已提交。本机 `main`
  领先 `origin/main` 7 个提交、落后 0；部署前用
  `git rev-list --left-right --count @{upstream}...HEAD` 复核，不得直接把
  远端旧 `main` 当作当前可部署版本。
- 本机 `socialeval-test` 已按当前工作区重建：API、Worker、PostgreSQL、Redis
  健康，前端和 Caddy 正常，迁移容器退出码为 0，数据库为 Alembic `019 (head)`
  （`016` submitter 注册与工作流、`017` 邀请绑定编辑单元、`018` invitation
  display_name、`019` submission resubmission chain）。
- 最近全量验证为后端 `297 passed`（`uv run pytest --cache-clear`，2026-08-06）；
  `uv lock --check`、`ruff check src/ tests/` 均通过。前端测试不在本仓库内，
  需在前端所属仓库核对。
- 编辑单元使用不可变期刊策略版本。管理员登记验证，单元负责人在编辑工作台签署，
  管理员不能代签；历史投稿绑定创建时的策略快照。
- 投稿人邮箱自助注册并验证，只能向正式启用期刊投稿；编辑、专家和管理员继续邀请
  开通。投稿人不能调用可指定模型的通用上传接口，结果须由编辑按报告版本明确发布。
- 试运行六维使用 GLM-5.2、Qwen3.7-Max、DeepSeek-v4-Pro、Kimi-k2.6，
  第二轮采用四模型同级匿名互评；正式启用单元继续使用其已批准快照。
- 未来五轴任务已经直接切换为 DeepSeek-v4-Pro 与 Qwen3.7-Max，配置版本为
  `v0.3`；历史 `v0.2` 的 DeepSeek-v4-Pro + Qwen3.6-Plus 结果不得回写。
- 合成法学稿端到端冒烟完成 62/62 个工作单元，模型调用和工作单元失败数均为 0；
  综合参考分、五轴、综合意见和内外报告均已生成，并按真实分歧进入专家复核。
- 两款升级模型的 24 篇隔离配对已完成；获授权样本的当前框架完整闭环仍为 1/6。
  合成冒烟稿不计入正式验证，不能据此跳过编辑抽样、单元负责人签署或正式启用门禁。
- `tests/validation-manifest.txt` 是用户保留的本地未跟踪文件；不要提交、删除或覆盖。


## 2026-09-24 期刊 profile 远端接续

`ssh social` 已连通；真实部署位于 `/home/jinyh/SocialEval`，基线 `737c14d`，
数据库 `019 (head)`。本次四文件配置/继承修复已构建并切换 API、Worker，二者 healthy；
生产配置自检、内部 ready 和公开 live 均通过。数据库备份与旧镜像回滚标签已保存。
期刊/策略/成员数据尚未变更，待管理员 API 凭据或短期凭据创建授权。

《法学》已经以 `law-science` 存在；不要直接运行按 `faxue` 匹配的 bootstrap。
交大法学目前有两名有效编辑、没有 unit_admin，不得自动升权补负责人。
具体镜像、备份位置、只读核查结果和下一步见
[期刊 profile 核查与远端接续](../editorial/journal-profile-review-2026-09-24.md#远端接续记录2026-09-24)。

## 2026-09-24 期刊配置与名称管理最终完成

本节替代上节“数据库配置待凭据”状态；部署与数据库实施均已完成。

- API、Worker、Frontend 已切换新镜像；API/Worker healthy，首页及内外健康检查通过。
- 管理员可在“期刊与编辑单元”分别修改期刊和编辑部名称，记录审计；冻结策略、历史
  报告不回写。初始化支持《法学》的历史代码 `law-science`，改名后仍不会重复创建。
- 新建《政治与法律》《上海政法学院学报（法治论丛）》及编辑部；复用《法学》并修正
  profile。三刊均为 shadow，各补齐两名有效 editor；没有 unit_admin，不自动升权。
- 学术月刊、东方法学绑定 trial 1.2；法学后续修正为 trial 1.3（见下节）。两家新刊为
  trial 1.1。交大法学仅增加
  trial 1.2，正式 1.1 和原 active 绑定保持不变。
- 原有 38 篇投稿绑定和 7 份策略快照内容/摘要均未改变；临时管理员 API Key 已撤销。
- 后端 83 项、前端 31 项测试通过，Ruff 和前端构建通过；部署镜像的隔离合成冒烟与
  编辑可见范围检查通过，没有调用模型或发送邮件。TypeScript 检查仍有原有 mock 数据
  缺少两个字段的问题，未在本次扩大修复范围。
- 本地工作区既有改动保留，未提交或推送。详细制品摘要、备份、策略 ID 和回退边界见
  [期刊实施记录](../editorial/journal-profile-review-2026-09-24.md#远端实施最终结果)。

## 2026-09-24 《法学》策略标识修正

用户反馈后确认《法学》1.2 的 profile 正确，但单元与快照仍保留《学术月刊》的策略
标识。已备份并通过受控事务新建 `faxue-v1 / 1.3`，切换《法学》trial 为
`88c48a64-7a01-49d6-ab52-a2261f772dd4`，原 1.2 retired。只更改新快照的 key 和版本号；
13 份既有快照内容、38 篇投稿绑定、其他期刊和成员不变，仍为 shadow，未正式启用。

本地修复脚本 6 项检查、线上配置隔离演练与切换后六刊合成验收通过；模型调用和邮件
均为 0。API/Worker 等服务 healthy，无需重建或重启。数据变更与审计同事务提交，未创建
临时凭据。制品、备份与回退边界见
[《法学》修正记录](../editorial/journal-profile-review-2026-09-24.md#法学策略标识修正2026-09-24)。

## 2026-11-30 生产备份底座、编辑流水线容错修复与存量恢复推进

- **Phase 0 备份与恢复演练通过**：
  - 在 `social` 部署 OpenSSL CMS（RSA-4096 + AES-256-CBC，服务端仅持公钥、私钥独立托管于本机 Mac `../SocialEval-backups/keys/`）12 小时定时本地加密备份（`30 2,14 * * *`）与 5 分钟健康检查 cron（`*/5 * * * *`，备份新鲜度告警阈值收紧至 20h，早于 24h RPO）。
  - 首次完整加密快照 `20261130T070143Z`（PostgreSQL 53.4MB + `/app/data` 16.8MB，Alembic `019`）与加密托管的 `.env.production` 均已拉取至本机仓库外 `../SocialEval-backups/social/` 并校验 SHA-256。
  - 使用 **Mac 副本**解密并导入隔离临时 `postgres:16-alpine` 容器完成 `pg_restore --exit-on-error` 演练，7 张核心表（`users=34`、`editorial_units=6`、`editorial_policy_versions=14`、`editorial_submissions=51`、`evaluation_tasks=51`、`ai_call_logs=2034`、`reports=64`）与生产逐表完全一致。
- **Phase 1 Git 三线拆分**：
  - 保护快照留存于 `wip/snapshot-20261130`；`six-dimension-v3-qian` 离线实验拆分至 `exp/v3-qian-benchmark`；9/24 生产 7 文件补丁（7/7 SHA-256 核验一致）并入 `main`；本次生产加固与修复在 `release/p0-editorial-recovery` 完成，保留用户未跟踪目录（`2026Qian/`、`2026结项/`、`tests/validation-manifest.txt`）不动。
- **Phase 2 代码修复与上线（已构建切换 `social` 的 `api`/`worker`，留存 `before-p0-recovery-20261130` 回滚标签）**：
  - 辅助模型解耦：`precheck`、`journal_fit` 及空 `opinion.synthesis_model` 默认回退统一指向显式平台配置 `qwen3.7-max-2026-06-08`（不再隐式回退 `providers[0]` 即 `glm-5.2`，不修改已冻结快照）。
  - `fit.py` / `opinions.py` / `ai_calls.py`：兼容 `reasons` 单字符串归一化、重试提示携带具体错误、`finish_reason=length` 仅允许一次有界短格式修复、契约校验失败在 `AICallLog` 准确记为 `failed` 并保留原始输出。
  - `workflow.py` / `admin.py` / `submitter.py` / `health.py`：各阶段异常先 `db.rollback()` 再统一标记 `EvaluationWorkUnit=failed` 并触发症状级告警；修复 `completed` 任务缺失 R2 槽位完整性校验；报告先于就绪状态和邮件落库；管理员 `retry` 支持 `completed + recovering` 原子防双击断点续跑；投稿人直读意见接口屏蔽 `recovering`/`withdrawn`；`/api/health/operations` 增报 `recovering_submissions` 与 `stalled_submissions`。
  - 后端 384+ 项测试、前端 31 项测试、Vite 构建、Ruff 与 `scripts/check_production_readiness.py` 全部通过；Worker 启动凭据探针通过，零 `Event loop is closed` 噪声。
- **Phase 2–3 存量恢复全部闭环与治理核查**：
  - 10–11 月全部 **7/7** 篇 `recovering` 稿件均已恢复完成并落库报告 v1（JSON+PDF），全部由 `qwen3.7-max-2026-06-08` 一次性通过 `journal_fit` / `opinion_synthesis`：
    - 2 篇卡 `opinion_synthesis`（交大法学 `ef8c4220`、`896c6c91`）：均转入 `awaiting_editor`，**六维与五轴新增调用数为 0**。
    - 5 篇卡 `journal_fit`（学术月刊 `4c685a8f`、`4571c2f3`；交大法学 `31a94c0b`、`f38363a9`、`17c66c75`）：均 62/62 工作单元终态（`4c685a8f` 转 `expert_review`，其余 4 篇转 `awaiting_editor`）。
  - 已将 8/12 历史稿件 `f11e7988`（`position_r1`）滞留的 2 条僵尸 `running` 工作单元准确回填为 `failed`（原因为 8/15 修复前 `qwen3.7-max` 输出 `length` 截断），待编辑确认后仅重跑五轴；9/2–9/4 的 7 篇 `awaiting_anonymization_confirmation` 按原人工门禁交编辑逐篇核对，不得绕过。
  - 已在 `social` 启用 `SOCIALEVAL_CHECK_STALLED=true` 5 分钟停滞与异常告警，并核验 `stalled_work_units=0`、`stalled_submissions=0`、10 月以来 `recovering=0`。
  - Phase 4 核查确认线上 `validation_runs=0` 且六刊 `unit_admin=0`；已加固 `set_rollout_state` 与 `policy-rollback` 均须校验有效签名验证记录，并在 `results/catalog.yaml` 正式将 `2026qian` 登记为校准与工程压测集。

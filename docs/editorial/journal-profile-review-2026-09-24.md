# 基础期刊 profile 核查（2026-09-24）

> 最新状态：名称管理、初始化兼容修复、六刊数据库配置和部署后验证均已完成。
> 三刊保持试运行，各有两名有效编辑；负责人仍待指定。此前“待凭据/待实施”段落为
> 当时交接记录，最终结果见“远端实施最终结果”；《法学》策略标识的后续修正见文末。

本次在本地配置中新增《法学》《上海政法学院学报（法治论丛）》《政治与法律》，
并核对原有《交大法学》《学术月刊》《东方法学》的适配口径。
配置真源为 [editorial-law-v1.yaml](../../configs/frameworks/editorial-law-v1.yaml)
的 `profiles`，初始编辑单元清单为
[constants.py](../../src/editorial/constants.py)。

## 依据与判断

下表来源均为期刊或主办机构公开页面，核对日期为 2026-09-24。
栏目为来源中的代表性栏目，不是永久、完整或排他的收稿清单。

| 期刊 | 核查结果与调整 | 官方来源 |
| --- | --- | --- |
| 交大法学 | 原概括方向基本正确，但遗漏制度比较、案例解释、交叉研究和数字法治。按现行简介补全；不沿用旧版宗旨或要求所有稿件采用实证方法。 | [现行期刊简介](https://lawreview.sjtu.edu.cn/ch/first_menu.aspx?parent_id=20180611071725035) |
| 学术月刊 | 原口径把原创性与跨学科价值写成适配条件，容易误排部门法研究。明确全刊为综合性人文社科刊物，当前单元只承接法学板块；跨学科方法不是必需条件。 | [官网期刊介绍](https://www.xsyk021.com/indexen.htm)、[国家哲学社会科学文献中心简介](https://ncpssd.cn/journal/details?gch=97001X&langType=1&nav=1) |
| 东方法学 | 原实践导向基本恰当，但“制度解释力”属于质量判断。补充基础理论、部门法、数字与智慧法治；特色方向不排除传统选题。 | [期刊介绍（2026-07-29）](https://dffx.cbpt.cnki.net/portal/journal/portal/client/news/dffx_db922688-adf9-430b-94cd-def1f4845b4d) |
| 法学 | 新增华东政法大学主办的《法学》，涵盖理论、部门法、比较法与法律史，体现理论与现实联系；与《华东政法大学学报》区分。 | [华东政法大学期刊介绍及投稿须知](https://www.ecupl.edu.cn/2023/0518/c622a201294/page.htm) |
| 上海政法学院学报（法治论丛） | 采用完整刊名；结合理论与法治实践，覆盖党内法规、数字经济、国家安全、新兴权利、交叉研究及涉外法治。不得仅限上海题材。 | [学报简介](https://www.shupl.edu.cn/xbbjb/2021/0319/c2244a87344/page.htm) |
| 政治与法律 | 理论与应用研究均可适配；经济刑法是特色方向，不是全刊范围。补充专论、实务研究、域外视野和史论等定位。 | [主办机构期刊动态与栏目说明](https://ilaw.sass.org.cn/2024/0511/c2514a570116/page.htm)、[2025 年总目录](https://ilaw.sass.org.cn/2025/1227/c2514a585960/page.htm) |

收稿范围是对公开简介和栏目说明的概括。目标读者、避免误排的说明和系统处理边界
属于本项目的适配设计判断，不冒充编辑部发布的逐条规则。
没有找到足以支持硬性排除的公开清单，因此各刊 `excluded_scope` 保持空列表。
原创性、论证强弱等继续由六维评价处理；不将刊物排名、作者资历或所属机构作为适配条件。
学术译介等特殊稿型由编辑确认处理路径。

## 生效边界与服务器接续

本次未连上 `social`：SSH 被会话自动审批机制拒绝，未读取或改写线上数据库。
上述“原有 profile”指本地 YAML，线上冻结快照仍待核对。

初始化与管理员手工创建编辑单元时，详细 YAML 字段原先被空列表及通用默认值覆盖；
现改为配置字段优先，默认值仅补缺。初始化新增三刊时保持 `shadow`，策略为 `trial`，
不自动正式启用，也不覆盖已有编辑单元或冻结策略。

### 已确认的实施范围

- 三本新刊进入编辑试运行，沿用《交大法学》的有效编辑及单元负责人，并保留对应角色；
  不复制专家，不发送邀请。已有成员角色冲突单独报告，不静默覆盖。
- 现有 `shadow` 单元在候选策略核验后绑定新 trial；现有 `active` 单元只建立候选 trial，
  保持当前正式策略。历史投稿继续使用原策略。
- 成员复用属于本次服务器操作，不加入通用初始化逻辑。

### 已完成的策略继承修复

指定 `based_on_id` 创建或更新草稿时，先校验基础快照摘要，再深拷贝完整快照，
替换 profile 和版本号。模型集名称未改变时保留基础版本中的实际模型列表与协议，
不重新读取当前注册配置；只有显式更换模型集才更新模型列表、模型集名和评审协议。
Prompt、框架、评分映射及其他快照字段均继承基础版本。没有基础版本的新策略仍从配置创建。

基础快照异常返回 `409`，跨单元引用或未知模型集返回 `400`，基础版本不存在返回 `404`；
这些失败均不创建新版本。接口路径、请求结构和数据库结构不变。

服务器连接恢复后：

1. 核对线上提交、服务、现有期刊代码及名称、编辑单元状态和冻结策略 profile。
   若三刊已以其他代码存在，先复用已有记录，避免重复创建。
2. 备份后交付本次配置与字段保留修复；通过管理员认证接口
   `POST /api/admin/editorial/bootstrap` 补齐确实缺失的期刊，或使用现有创建接口。
3. 对已有期刊，基于线上当前策略创建新草稿，仅调整 profile，保留其模型、Prompt、
   评审协议及其他快照字段；不要以本地完整快照直接覆盖线上版本。
   必须先部署上述继承修复，再使用该接口；若新草稿与基础版本在 profile 和版本号之外
   存在差异，停止绑定并核查原因。profile 相同则跳过，版本号使用该单元下一可用版本。
4. 按确认范围幂等补齐三刊成员，核对创建结果、审计记录、新稿绑定策略和编辑可见性。
   仅采用合成投稿检查流程，不调用真实模型或重评历史稿件。本次不执行正式启用。
5. 回退时恢复原镜像和记录的 trial 绑定；新增记录保留审计并停用，不删除历史数据，
   不以整库恢复覆盖操作后产生的新投稿。

## 本地验证

- 验证命令（62 项通过）：

  ```bash
  uv run pytest tests/test_api/test_editorial_policy_inheritance.py \
    tests/test_api/test_journal_profiles.py tests/test_api/test_editorial.py \
    tests/test_api/test_submitter_workflow.py tests/test_editorial \
    tests/test_knowledge/test_registry.py -q --tb=short
  ```

- 改动 Python 文件的 Ruff 检查、格式检查和 `git diff --check` 通过。
- 新增测试覆盖六刊初始化、完整 profile 保留、重复执行幂等、已有 active/trial
  快照不变，以及管理员手工创建单元时保留详细配置。
- 策略继承回归覆盖字典/JSON 字符串快照、部署定制 Prompt、同名模型集保持、显式切换、
  摘要异常、跨单元引用、缺失基础版本、未知模型集，以及合成新旧投稿的版本绑定。
- 未调用真实模型；未验证服务器记录、前端展示或正式投稿启用状态。

## 远端接续记录（2026-09-24）

本次已通过 `ssh social` 连通并完成代码部署；以下实测结果替代上文“未连上”状态。
**数据库中的期刊、策略与成员更新尚未执行，仍待管理员认证凭据。**

### 已核实的线上状态

- 实际部署目录：`/home/jinyh/SocialEval`；部署基线为 `737c14d`，使用
  `docker-compose.prod.yml`，数据库为 `019 (head)`。
- 《交大法学》为 `active`，正式策略仍为
  `b0146939-817d-4c0f-a938-e2f9538a13cf`（1.1），没有 trial 绑定。
- 《学术月刊》《东方法学》为 `shadow`，当前 trial 均为 1.1。
- 《法学》已经存在，期刊代码为 **`law-science`**，单元 ID 为
  `9da8f3d1-37d6-4efe-b57e-df2b2712e06f`；当前为 `shadow`，trial 为
  `1fc3f10c-871a-40ca-8741-e8ffdcc739b6`（1.1），误用了《学术月刊》的 profile。
  应复用该期刊和单元，基于原 trial 仅调整 profile 和版本号；保留历史 policy_key
  与其余快照字段，不能改写旧快照。
- 《上海政法学院学报（法治论丛）》《政治与法律》尚不存在，应通过已有管理员创建
  接口补齐。**不要在该服务器直接调用 bootstrap**：本地清单中的 `faxue` 与已存在的
  `law-science` 不同，当前初始化函数只按代码匹配，会重复创建《法学》。
- 《交大法学》有两名有效成员，账户角色和成员角色均为 `editor`；没有可复用的
  `unit_admin`。可按既定授权补齐两名编辑，负责人缺口保留，不能将编辑自动升为负责人。
- 核查时有 38 篇历史投稿；7 份既有策略快照均通过摘要校验。

### 已完成的交付与验证

仅交付本次四文件补丁：`editorial-law-v1.yaml`、`editorial_admin.py`、
`bootstrap.py`、`constants.py`。本机其他未提交内容保持原状；未将本机较新的凭据探测、
运维告警等无关提交并入本次发布。远端部署基线的既有功能继续保留。

- 补丁 SHA-256：`af504e7aaf86cf30770d3fbeceee09f664b3f99ac6abe9e29bcce802f88bf358`。
- API 新镜像：`sha256:5d76e0a1eebfe1758b8225d5e3aeb617e4520b584642c2c52c3f897bac6f8dd6`。
- Worker 新镜像：`sha256:df20e551ee4b36be93f4c68d65ca022ed6e603261973148baeb558a3b53e8441`。
- 构建与 `up -d --no-deps api worker` 完成；API、Worker 均为 healthy。
- 生产配置自检通过；内部 `/api/health/ready` 为 200，database、redis、storage
  全部为 ok；公开 `/api/health/live` 为 200。
- API、Worker 容器内四文件 SHA-256 与本机逐一一致。
- 本机再次运行上列回归集：62 passed；仅有既有依赖弃用警告。`git diff --check` 通过。
- 未创建短期凭据，未改写期刊、策略或成员，未发送邀请；本次操作未触发模型任务。
  合成投稿绑定和编辑可见性的远端实施后验证尚待完成。

### 备份、脚本与下一步

服务器受限目录：`/home/jinyh/socialeval-releases/journal-profile-20260924/`。
其中已保存 `postgres-before.dump`（40,892,384 字节，`pg_restore --list` 检查通过）、
`source-before.tar.gz`、部署前 commit/工作区状态/镜像 ID、补丁和 `build.log`。
数据库备份 SHA-256 为
`34703f3028b1d64010977b6f267b3811af44667c07c94c84c95a4a7e3c013932`。
备份未执行临时数据库恢复演练。

旧镜像已加回滚标签：

- `socialeval-api:before-journal-profile-20260924`
- `socialeval-worker:before-journal-profile-20260924`

该目录的 `apply_profiles.py` 已完成语法检查和线上只读预检，按期刊名及既有码复用
记录，使用认证 HTTP API 创建期刊/单元、派生草稿、冻结 trial 和补齐成员；在绑定前
严格比较完整快照，并检查旧快照、历史投稿绑定、成员角色、编辑访问范围及审计。
默认运行只读计划；执行参数 `--apply-authorized-temporary-key` 会创建一个 20 分钟
短期管理员 API Key，仅在进程内使用，并在 `finally` 中撤销及记录审计。
**该执行分支尚未获准运行**；不能以本次 SSH/部署权限代替凭据创建授权。

待用户提供服务器上既有管理员凭据的安全路径/变量名，或明确授权创建并撤销本次短期
API Key 后，再执行数据库阶段。若使用既有凭据，需要先相应调整脚本认证入口。
执行前重新核对线上状态和备份时点；完成后将脚本生成的 before/result JSON 从容器内
受限临时目录保存到上述服务器运维目录，并补做不调用模型的合成投稿绑定验证。
不要把合成检查计入正式启用验证。

## 名称管理与初始化兼容实施（2026-09-24）

本轮采用三个 `gpt-6-sol` 实施代理（后端 high、前端 medium、初始化兼容 high），
并由 `gpt-6-astra/high` 独立审查；主代理整合改动、修复审查问题并独占远端操作。

### 已实现与验证

- 管理员新增 `PATCH /api/admin/editorial/journals/{journal_id}` 与
  `PATCH /api/admin/editorial/units/{unit_id}`，仅接受 `name`；去除首尾空白后
  1–255 字符，额外字段拒绝。名称与审计同次提交，保留代码、归属、成员、启用状态
  及策略绑定，不修改冻结快照。
- “期刊与编辑单元”列表新增独立名称编辑入口，支持取消、提交中、失败重试和成功
  刷新。同一期刊多个编辑单元只在点击行展开表单，保存后共同刷新刊名。
- 初始化匹配顺序为规范代码、配置声明的历史代码、完整刊名；《法学》的历史代码
  `law-science` 已登记为别名，改名后仍可复用。歧义返回 409 并回滚整个初始化事务。
  该修复部署后，上节因 `faxue` 与 `law-science` 不同而禁止直接 bootstrap 的技术原因
  已消除；已有策略 profile 的升级仍必须通过派生版本完成，bootstrap 不负责更新。
- 后端相关回归 83 passed；前端 31 passed；前端构建、七个相关 Python 文件的 Ruff
  检查与格式检查、`git diff --check` 通过。浏览器合成管理员界面已核验名称保存、
  成功提示、列表刷新和页面排版。
- TypeScript 检查仍报告既有 `src/web/src/lib/mockData.ts:249` 缺少
  `author_releases`、`withdrawal_requests`；该文件与 HEAD 的 SHA-256 相同，本次未改写。
- 一次性数据库实施脚本在隔离 SQLite 和真实 API 路由上完成正常执行、重复执行、
  建刊后响应丢失、草稿创建后响应丢失、trial 冻结后响应丢失演练；均可恢复且不重复
  创建记录，合成短期凭据均在成功和失败路径撤销。
- 运维脚本补齐 journals 基线、逐步事件日志和 inactive 成员恢复记录；读取用户与
  历史投稿时只取本次所需字段。执行前要求来源成员仍为两名有效 editor，变化时停止。

### 本轮交付与回退锚点

- 发布目录：`/home/jinyh/socialeval-releases/journal-management-20260924/`。
- 六个运行时文件增量补丁 SHA-256：
  `75c9f35d9286eaed3854442d5bb2a1de1b15af6e93dad931bdc23b6986bcd320`。
- 六个部署前文件摘要均与本轮本地基线匹配；保留远端此前的 profile 与继承修复。
- 新数据库备份 `postgres-before.dump` 已通过 `pg_restore --list`，SHA-256：
  `8d696119e0fa9573faf14fc4e26085c378200407ad78f248c46925437aa9f5b9`。
- `source-before.tar.gz` SHA-256：
  `c54e3d85b676362d3a361c86b4cb11f75afaf93163928906ef0653159b0abca7`。
- API、Worker、Frontend 旧镜像分别保存为
  `socialeval-{api,worker,frontend}:before-journal-management-20260924`。
- 目录中保留 `before.sha256`、`after.sha256`、增量补丁、部署前工作区 patch、
  `apply_profiles.py` 及 `smoke_deployed_isolated.py`。没有上传本地环境文件或凭据。

### 远端实施最终结果

本轮在执行权限确认中明确包含了创建本次专用、20 分钟有效的管理员 API Key、
认证接口数据操作和结束后撤销；数据库阶段已完成。临时 Key 未输出或写入文件，
已撤销并复核审计，当前本次命名的有效临时 Key 数为 0。

| 期刊 | 编辑单元 | 状态 | 当前 trial | 有效编辑数 |
| --- | --- | --- | --- | --- |
| 交大法学 | 交大法学编辑部 | active，正式策略仍为 1.1 | 1.2，仅候选 | 2 |
| 学术月刊 | 学术月刊法学板块 | shadow | 1.2 | 4 |
| 东方法学 | 东方法学编辑部 | shadow | 1.2 | 1 |
| 法学 | 法学编辑部 | shadow | 1.3（后续标识修正） | 2 |
| 上海政法学院学报（法治论丛） | 上海政法学院学报编辑部 | shadow | 1.1 | 2 |
| 政治与法律 | 政治与法律编辑部 | shadow | 1.1 | 2 |

《法学》复用了 `law-science`，未重复创建；1.2 的 profile 已正确对应《法学》，但仍
继承了错误标识 `academic-monthly-law-v1`。该遗漏已通过新建 1.3 修正为 `faxue-v1`，
旧冻结版本保持原样供历史投稿追溯；见文末修正记录。

各刊候选 trial ID：

- 交大法学：`c003c852-312c-4e66-8015-a76807ed3729`。
- 学术月刊：`4ccf2d44-e8fd-447c-8401-4d4aef57a38c`。
- 东方法学：`8f5e94aa-c806-439a-870d-fc721ab98dc0`。
- 法学：`88c48a64-7a01-49d6-ab52-a2261f772dd4`（后续 1.3）；原 1.2 已 retired。
- 上海政法学院学报（法治论丛）：`c7858681-50ac-45c7-b2ea-06e9753e83f2`。
- 政治与法律：`597cec7e-9743-4514-a529-f60ef563799b`。

三刊没有 unit_admin：来源单元当时只有两名有效 editor，已按原角色补齐，没有升权、
复制专家或发送邀请。本次没有正式启用新单元。

### 最终验证与运行制品

- API、Worker 均 healthy，Frontend 正常运行；生产自检通过，内部 ready、公开 live
  与首页均为 200，OpenAPI 包含两个新的 PATCH 接口。
- API 和 Worker 容器内六个交付文件的摘要均与本地交付清单一致。
- 公网首页实际加载的 JavaScript 已核验包含名称编辑说明和新的 PATCH 客户端。
- 六刊更新完成后的独立只读复核通过：38 篇既有投稿绑定、7 份既有快照内容与摘要、
  原单元 rollout_state 和正式策略绑定均未改变。旧 trial 被替换后按既有机制 retired。
- 对线上配置副本的隔离 SQLite 冒烟通过：6 篇合成新投稿选择正确策略，4 条合成历史
  绑定保持原策略；核验 6 个有效编辑账户的可见范围，并验证普通编辑不能改名。
- 同一隔离环境验证管理员改名、改名后 bootstrap 不重复建刊及全部原快照不变。
  模型调用和邮件投递均为 0；合成稿及合成凭据仅存在于隔离库，未进入生产投稿库。
- 合成冒烟不计入正式验证，未替代负责人签署或正式启用门槛。

最终镜像：

- API：`sha256:5b7da00ca3fc9768a8aa12db5ac85575c2617a4ac142fd644a7500cb905789b1`。
- Worker：`sha256:904ada0cf66af21e2c28fe275d42c415e90db9112c1249727c244279a61bef5e`。
- Frontend：`sha256:d9c494ccf5310f5456dccb3a45695feb033f012f9f291b49909e2420b656fb77`。

写入前额外刷新了 `postgres-before-data.dump`，`pg_restore --list` 通过，SHA-256 为
`e254dd549db05389ae8a915d8ef894815a393ecc0a2ee4c7626ec196aa38a4ea`。
上述发布目录还保留 `apply.log`、`operation-state/before.json`、
`operation-state/events.jsonl`、`operation-state/result.json`、
`smoke-before-data.log` 和 `smoke-after-data.log`。备份没有执行临时 PostgreSQL 恢复演练。

若需回退应用，使用本轮三个 `before-journal-management-20260924` 镜像标签；源码只
反向应用本轮增量补丁，先执行 `git apply -R --check`，不要重置或覆盖远端其他改动。
若需回退本次数据，以 `before.json` 和事件日志逐项核对并在受控事务中恢复原 trial
绑定、版本状态和本次成员变更，记录审计；新增期刊/单元停用保留，不删除记录。
当前 `/policy-rollback` 只支持曾正式启用的策略，不能用它恢复这些 trial。
回退前检查是否存在后续配置修改，不覆盖操作后新增投稿、历史快照或其他成员变更。

## 《法学》策略标识修正（2026-09-24）

用户指出“法学编辑部”显示《学术月刊》策略。线上只读核对确认：当前 1.2 的 profile
已是《法学》，但单元、策略行和快照 `key` 都仍是 `academic-monthly-law-v1`。
这是前一轮完整继承时遗漏的标识修正，不能只改界面文字掩盖。

现已在备份后通过受控数据修复事务新建 1.3，并切换《法学》的 trial 绑定：

- 单元：`9da8f3d1-37d6-4efe-b57e-df2b2712e06f`，仍为 `shadow`。
- 新 trial：`88c48a64-7a01-49d6-ab52-a2261f772dd4`，策略行与快照均为 `faxue-v1`。
- 基础版本：`3d7d7420-baca-415c-b967-60fe2568fca9`（1.2），状态改为 `retired`。
- 新快照只改 `key` 和 `version`；profile、模型、Prompt、协议及评分配置完整继承。
  新摘要：`463bc8659d4fe6495a8ad47aafa17f32c2eb78ad111b1f29c07f742afb757dc5`。
- 全部 13 份既有策略快照内容/摘要和 38 篇既有投稿绑定不变，其他期刊、成员、正式策略
  绑定不变。历史版本中的旧标识保留，以确保历史可追溯。

现有草稿 API 不支持修改策略标识，因此此次采用指定单元、基础版本 ID 和摘要的
一次性脚本，未扩展通用接口、改动应用代码或重启服务。修改与审计在同一事务提交；
审计动作 `repair_faxue_trial_policy_key`，`actor_id=null`，记录 SSH 运维身份及用户指令，
没有冒用管理员账户，也没有创建临时凭据。重复执行只验证并返回 `already_correct`。

验证结果：

- 本地脚本 6 项检查通过：正常修正、幂等、回滚，以及 active 状态、摘要异常、profile
  不符和版本冲突拒绝写入；正常修正与幂等合并在同一测试中。
- 基于线上配置的隔离演练、切换后隔离验收均通过：6 刊合成投稿绑定、4 条合成历史绑定、
  6 个编辑可见范围检查，以及名称修改与初始化幂等。模型调用和邮件投递均为 0。
- API、Worker、PostgreSQL、Redis 均 healthy，Frontend 正常运行。
- 本地既有代码及未提交修改均保留；本次仅更新交接文档。

远端制品目录：`/home/jinyh/socialeval-releases/faxue-policy-key-20260924/`。
包含 `repair.py`、`rehearse.py`、`rehearse.log`、`apply.log`、`smoke-after.log`、
`operation-state/before.json`、`operation-state/result.json` 和 `postgres-before.dump`。
备份经 `pg_restore --list` 检查，未进行临时 PostgreSQL 恢复演练；备份 SHA-256：
`c01bd93379215c04d4d994eb8952f51f8dd4fe1fd2f246f8436ba4d76e64b122`。

若需回退，先确认该单元仍绑定上述 1.3 且没有后续配置变更，在带审计的事务内将
1.2 恢复为 trial、恢复单元旧 key/版本/绑定，并将 1.3 设为 retired；不删除新版本或
回写投稿。已绑定 1.3 的投稿继续保留 1.3，不用整库恢复覆盖后续数据。

## Context

MODULE_NAV 仅列一级模块，MODULE_TABS 持有实际页签。面板弹窗会保留输入框。

## Goals / Non-Goals

让用户按界面原词搜索，保留动作、旧名称和助手独立入口。不改页面层级。

## Decisions

追加可见模块的页签命令后按 destination 合并，避免维护第二份词表。组字时让输入法处理按键。面板每次打开时恢复焦点。

## Risks / Trade-offs

保持已有命令优先级，新入口排在后面。若出现错误路由可单独回退前端提交。

基线浏览器脚本在首个用例前因旧模型文件缺失退出。Web 验收改为校验真实小羊 PNG 和响应，桌面独立验收不在此次范围。

用 Ant Design 表单 name 隔离转写字段 ID，保持提交字段名和供应商表单不变。

原全局样式假定按钮为导航直接子节点，实际按 section 分组。将窄屏布局归回 Sidebar 模块，保留分组和键盘顺序。

设置截图同时显示咩咩与 Haru。按 NOTICE 的素材替换说明清理过期文案，复用现有 useCompanionName 和 companionText，仅处理界面模板。

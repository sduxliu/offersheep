## Why

AppShell 将快速打开交给 CommandPalette。它枚举模块和部分命令，漏掉刷题、我的经历、参考知识三个目标，且组字时也会执行键盘命令。目标是三个入口全部可达，每个目标一条，选词零误触。

## What Changes

复用现有页签名称和目标，保留旧搜索词。统一伙伴昵称。修复输入法按键冲突和重新打开面板时的输入焦点。

## Capabilities

### New Capabilities

- `command-palette` 快速打开的搜索和键盘交互

- `settings-forms` 转写和供应商表单标识隔离
- `workspace-navigation` 窄屏导航和首屏可操作性

### Modified Capabilities

无。

## Impact

仅前端导航、设置和测试，不改数据、权限或路由协议。

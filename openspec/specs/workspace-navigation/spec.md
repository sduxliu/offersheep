# workspace-navigation Specification

## Purpose

确保用户在窄屏窗口能从导航进入工作区并直接操作核心功能。侧栏切换为顶部导航后仍需为正文留出实际可用的高度，以便从练习流程返回时立即继续操作。

## Requirements

### Requirement: 窄屏导航保留工作空间
窄屏导航 SHALL 为主要操作保留首屏空间。

#### Scenario: 窄屏面试
- **WHEN** 用户在 430 × 932 窗口返回面试主页
- **THEN** 快速模拟按钮完整可见且能点击，页面没有横向溢出

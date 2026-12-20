# settings-forms Specification

## Purpose

确保设置页中同名业务字段的标签与焦点指向各自的表单控件。切换供应商编辑页时，隐藏的转写设置仍会挂载，用户修改转写模型不应改变供应商草稿。

## Requirements

### Requirement: 配置字段独立
同时挂载的模型配置和语音转写表单 SHALL 使用独立的控件标识。

#### Scenario: 编辑模型名称
- **WHEN** 用户点击语音转写的模型标签并修改转写模型
- **THEN** 焦点落在转写模型，供应商模型不变

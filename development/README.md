# Development Documentation

本目录统一管理系统开发文档，按系统模块分目录。这里存放架构、开发规范、接口契约、决策记录与验证状态；不存放运行代码。

## 模块文档

- [Distribution](distribution/README.md)：跨客户端技能分发模块的开发文档入口。
- [System Architecture](SYSTEM_ARCHITECTURE.md)：系统模块边界、代码位置与文档组织约定。

## 目录约定

- 系统级实现代码、配置和自动化测试归入 `system/<module>/`。
- 对应的开发文档归入 `development/<module>/`。
- 跨模块架构与全局开发约定放在本目录根部。
- 技能内容仍以 `skills/` 为唯一规范来源；作品资料仍归入 `projects/`。
- 新模块必须同时登记代码入口和文档入口；不得把开发文档放回代码目录。

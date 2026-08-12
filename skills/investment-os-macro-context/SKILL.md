---
name: investment-os-macro-context
description: 读取 Investment OS 冻结的宏观温度板快照，只在宏观环境改变组合行动时补充简短背景。
---

# Investment OS 宏观上下文

先读取任务 `context.json` 顶层的 `macro_context`。这是创建任务时从本机 `market-data/macro/latest.json` 深拷贝的冻结事实，不是当前实时行情。

## 解释规则

- `status=valid` 表示刷新时可用；`status=stale` 表示数值沿用旧缓存，必须明确旧缓存/过期和本次错误；`status=missing` 表示不能使用该数值，不得补成 0、猜测或用它生成阈值结论。
- 规则化 `headline` 由服务端按结构化值生成。不要重新发明评分、预测或交易信号。
- 10Y-2Y 负值可说明为“倒挂”，但它本身不扩大 headline，也不自动改变持仓纪律。
- 宏观快照只作为冻结背景；联网补充资料可以解释传导，但不能静默覆盖快照值。任何补充资料都要按主 Skill 约定写入来源记录。
- 正文只有在宏观环境实际改变持仓、观察池优先级或下一步验证时才引用；否则留在数据提示或省略，避免宏观背景喧宾夺主。

如果 `macro_context` 为 `null`，明确说明宏观缓存不可用，不阻止任务继续执行。

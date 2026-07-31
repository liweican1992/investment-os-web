# 本地投资数据契约

## 事实来源优先级

1. 已确认成交和实际持仓档案
2. `daily_reviews.csv` 的不可覆盖收盘快照
3. `decisions.csv` 的决策与人工验证状态
4. Markdown 研究报告
5. 晨报草稿、网页本地备注

## 仪表盘 JSON

`export_dashboard_data.py` 生成：

- `generatedAt`：导出时间（本地时区）
- `workspace`：数据工作区
- `latestReview`：最新收盘快照及已解析的持仓、观察池、指数
- `reviews`：最近的收盘快照，供趋势图使用
- `decisions`：最近决策台账
- `reports`：工作区根目录的 Markdown 研究报告文件

网页只展示和临时保存信息；真实成交、成本与持仓的更新必须回到原始持仓档案或台账工具完成。

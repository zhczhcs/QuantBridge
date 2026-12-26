# QuantBridge

[在线回放](https://zhczhcs.github.io/QuantBridge/) · [English](README.md) · [代码来源与本地接入](PORTING.md)

这个仓库从个人投资研究平台中抽取了 A 股条件筛选和行情摘要模块。调用方传入结构化参数，Python 从 SQLite 只读查询数据，返回命中项、判断依据、数据时间和覆盖情况。网页和命令行默认使用合成行情。

[![查看盘中筛选回放](docs/preview.png)](https://zhczhcs.github.io/QuantBridge/)

## 缺一根 K 线会怎样？

在回放中选 11:30，条件设为涨幅至少 1%、最近 15 分钟成交量至少为过去五个交易日同时段均值的 1.3 倍。

- **JUNO** 涨了 3.92%，但历史对比窗口缺一根 K 线。要求两项都满足时，结果为未知。切换到任一满足，涨幅已经足够，结果变为命中。
- **AURX** 最近三根五分钟线合计 110,700 股，过去五个交易日相同窗口平均 68,640 股。接口以百分数返回约 161.28%，网页显示约 1.61 倍。

点击 **View tool call** 可查看查询参数和原筛选引擎的精简响应。网页展示 24 个时间点、两档涨幅和两种组合方式，共 96 组预计算结果。全部名称和行情均为合成，数字编码可能与真实证券重合。

## 本地运行

在仓库根目录使用 Python 3.11 或 3.12，无需安装第三方包。

```bash
python -m quantbridge screen
python -m quantbridge screen --where change_pct gte 1 --where intraday_relative_volume gte 5:130
python -m quantbridge screen --where above_min5_ma20 eq true
python -m quantbridge serve
python -m unittest discover -s tests -v
```

启动后访问 http://127.0.0.1:8765/ 。`GET /tool` 查看参数定义，`POST /screen` 仅使用临时合成库。命令行可通过 [本地接入说明](PORTING.md#local-inputs) 读取符合表结构的自有快照。日历仅覆盖 2026 年。

## 公开范围

- 从原项目抽取了行情读取、手股换算、相对成交量、VWAP 和五分钟 MA20 判断、条件组合、排序分页、行情摘要和参数解析。
- 公开版新增了合成数据、临时建库、命令行封装、本地 HTTP 接口和网页回放。网页直接读取 Python 的计算结果。
- 未公开真实行情库、持仓、交易流水、私有策略、服务配置和密钥。仓库不连接行情供应商、模型或交易账户。

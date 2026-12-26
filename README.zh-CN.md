# QuantBridge · 可解释的股票筛选与回放

[在线体验](https://zhczhcs.github.io/QuantBridge/) · [English](README.md) · [筛选代码](quantbridge/screen.py) · [自动化测试](tests/test_screen.py)

如果让 AI 找出“截至上午 11:30，涨幅至少 1%、累计成交量达到过去五天同时段均量 1.3 倍的股票”，遇到行情缺失怎么办？

QuantBridge 将结果分为**命中、未命中、无法判断**。每个标的都能展开查看计算依据。页面中的 12 个代码、价格和成交量全部由程序生成，筛选阈值仅供演示。

[![QuantBridge 行情回放和筛选依据](docs/preview.png)](https://zhczhcs.github.io/QuantBridge/)

## 试着复现三种缺数情况

| 选择标的 | 拖动时间 | 观察结果 |
| --- | --- | --- |
| ELMR | 10:25 → 10:30 → 10:35 | 中途少了一根 K 线。最新价格恢复后，当天累计成交量仍有缺口。 |
| JUNO | 11:30 | 当天数据齐全，历史对照窗口缺一根。展开明细可以找到缺数的历史交易日。 |
| LUMA | 11:15 → 11:30 | 报价停止更新，系统不会拿旧价格代替当前价格。 |

默认时点的筛选结果为 3 个命中、6 个未命中、3 个无法判断。点击 **View tool call** 可查看当前筛选参数和返回给 AI 的精简 JSON。

## 数据怎么处理

1. [模拟行情源](quantbridge/feed.py) 分别用股和手提供成交量，演示约定每手 100 股。
2. [筛选引擎](quantbridge/screen.py) 按所选时点截断当日数据，计算相对昨收涨跌幅，以及当日累计成交量与过去五个交易日同时段均量之比。
3. 两个指标保留两位小数，达到阈值即命中。数据不足时优先返回 `unknown` 和具体原因，不用零填补缺口。
4. [本地接口](quantbridge/__main__.py) 通过 `GET /tool` 提供工具定义，宿主程序将模型生成的参数发给 `POST /screen`。设置 `detail: true` 可查看原始单位、换算后的股数和历史对照值。

## 本地运行

只需 Python 3.11 或更高版本，无需第三方库和 API 密钥。

```bash
git clone https://github.com/zhczhcs/QuantBridge.git
cd QuantBridge
python -m quantbridge serve
```

打开 [本地页面](http://127.0.0.1:8765/)。只体验界面也可以直接双击本地的 `docs/index.html`。网页使用 Python 导出的 24 个时点快照，在浏览器内完成筛选，无需连接服务器。

```bash
python -m quantbridge tool
python -m quantbridge screen
python -m quantbridge export
python -m unittest discover -s tests -v
```

依次查看工具定义、运行默认筛选、重新生成回放数据和运行测试。

本仓库只展示数据处理与工具接口。没有接入模型、真实账户、券商或实盘数据，不包含私人策略及收益记录。

"""Create a standalone scientific comparison plot from frozen result JSON."""
import json
from pathlib import Path

from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.font_manager import FontProperties
from matplotlib.ticker import MaxNLocator

ROOT = Path(__file__).resolve().parent
report = json.loads((ROOT / 'outputs/results.json').read_text(encoding='utf-8'))
decision = json.loads((ROOT / 'deployment.json').read_text(encoding='utf-8'))
names = {
    'mean_1d': '近 1 天均速 · 最终保留', 'mean_3d': '近 3 天均速（原默认）', 'mean_7d': '近 7 天均速',
    'ols_1d': '近 1 天线性回归', 'ols_3d': '近 3 天线性回归', 'ols_7d': '近 7 天线性回归',
    'ewma_half1d': '指数加权（半衰期 1 天）', 'ewma_half3d': '指数加权（半衰期 3 天）',
    'theilsen_7d': 'Theil–Sen 稳健回归', 'seasonal_naive7': '沿用上周同期',
    'ses_28d': '简单指数平滑', 'holt_damped28d': 'Holt 阻尼趋势',
    'arima100_28d': 'ARIMA(1,0,0)', 'arima011_28d': 'ARIMA(0,1,1)',
    'arima110_28d': 'ARIMA(1,1,0)', 'no_change': '余额不变基线',
}
order = sorted((key for key in names if key != 'no_change'),
               key=lambda name: report['summary'][name]['dev_score'])
font = FontProperties(family='Microsoft YaHei', size=10)
fig = Figure(figsize=(12, 8.6), dpi=160, facecolor='white')
FigureCanvasAgg(fig)
axes = fig.subplots(1, 2, sharey=True)
for axis, horizon, title in zip(axes, (24, 72), ('未来 1 天', '未来 3 天')):
    for i, name in enumerate(order):
        stats = report['summary'][name]['metrics']
        axis.barh(i - .18, stats['dev'][str(horizon)]['mae'], height=.32, color='#C8D6DC')
        value = stats['test'][str(horizon)]['mae']
        axis.barh(i + .18, value, height=.32, color='#007B65' if name == decision['method'] else '#507C95')
        axis.text(value + .12, i + .18, f'{value:.2f}', va='center', fontsize=8, color='#19332F')
    counts = report['summary']['mean_1d']['metrics']
    axis.set_title(f"{title} · 后段测试 n={counts['test'][str(horizon)]['n']}", fontproperties=font, pad=12)
    axis.set_xlabel('平均绝对误差（度）↓', fontproperties=font)
    axis.set_yticks(range(len(order)), [names[name] for name in order], fontproperties=font)
    axis.tick_params(axis='both', length=0, labelsize=8)
    axis.xaxis.set_major_locator(MaxNLocator(5))
    axis.grid(axis='x', color='#E8EEEF')
    axis.set_axisbelow(True)
    axis.margins(x=.17)
    for spine in axis.spines.values():
        spine.set_visible(False)
axes[0].invert_yaxis()
fig.suptitle('同一批历史记录上的预测方法比较', fontproperties=FontProperties(family='Microsoft YaHei', size=16), y=.97)
fig.text(.30, .925, '浅灰：开发段    蓝色：后段测试    绿色：最终保留', fontproperties=font, color='#576D73')
fig.text(.03, .035, '按开发段综合表现排序；后段用于部署复核。缺失/不收敛统一回退近 1 天均速。\n'
                   '目标排除了可见充值与异常；三天目标重叠，样本少，不能解释为普遍最优。',
         fontproperties=FontProperties(family='Microsoft YaHei', size=9), color='#576D73')
fig.subplots_adjust(left=.28, right=.97, bottom=.12, top=.88, wspace=.18)
fig.savefig(ROOT / 'outputs/comparison.png')
fig.savefig(ROOT / 'outputs/comparison.svg')
print('Saved outputs/comparison.png and outputs/comparison.svg')

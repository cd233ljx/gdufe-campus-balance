<script setup lang="ts">
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { use, graphic, color } from 'echarts/core'
import { LineChart } from 'echarts/charts'
import {
  GridComponent,
  TooltipComponent,
  MarkLineComponent,
  MarkPointComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { useReducedMotion } from 'motion-v'
import { stamp, display, type Trend } from './data'

use([LineChart, GridComponent, TooltipComponent, MarkLineComponent, MarkPointComponent, CanvasRenderer])
const props = defineProps<{ data: Trend; limit: string | null }>()
const reduced = useReducedMotion()
const palette = getComputedStyle(document.documentElement)
const trendColor = palette.getPropertyValue('--trend').trim()
const forecastColor = palette.getPropertyValue('--forecast').trim()
const option = computed(() => {
  const { points, forecast } = props.data
  const end = points[points.length - 1]
  const lines =
    props.limit == null
      ? []
      : [
          {
            yAxis: +props.limit,
            lineStyle: { color: '#be8136', type: [4, 4], width: 1 },
            label: {
              show: true,
              position: 'insideStartTop',
              formatter: props.limit + ' 度提醒线',
              color: '#905620',
              fontSize: 11,
            },
          },
        ]
  const line = {
    type: 'line',
    showSymbol: false,
    connectNulls: false,
    symbol: 'circle',
    symbolSize: 6,
    clip: true,
  }
  const span = end[0] - points[0][0]
  return {
    animation: !reduced.value,
    animationDuration: 420,
    animationDurationUpdate: 280,
    animationEasing: 'cubicOut' as const,
    animationEasingUpdate: 'cubicOut' as const,
    grid: { left: 36, right: 18, top: 16, bottom: 29 },
    textStyle: { fontFamily: 'Segoe UI, Microsoft YaHei UI, sans-serif', color: '#686d77' },
    tooltip: {
      trigger: 'axis',
      renderMode: 'richText',
      confine: true,
      backgroundColor: '#292d36',
      borderWidth: 0,
      textStyle: { color: '#fff', fontSize: 12 },
      axisPointer: { lineStyle: { color: '#a4a8b1', type: 'dashed' } },
      formatter: (rows: { value: [number, number | null]; seriesName: string }[]) => {
        const r = rows.find((row) => row.value[1] != null)
        return r ? stamp(r.value[0]) + '\n' + r.seriesName + '   ' + display(r.value[1]) + ' 度' : ''
      },
    },
    xAxis: {
      type: 'time',
      min: 'dataMin',
      max: 'dataMax',
      splitNumber: 5,
      axisTick: { show: false },
      axisLine: { show: false },
      axisLabel: {
        hideOverlap: true,
        fontSize: 11,
        margin: 12,
        formatter: (v: number) =>
          span < 86400000 && !forecast.length ? stamp(v).slice(6) : stamp(v).slice(0, 5),
      },
    },
    yAxis: {
      type: 'value',
      min: 0,
      splitNumber: 4,
      splitLine: { lineStyle: { color: '#e8e9ed', type: 'dashed' } },
      axisLabel: { fontSize: 11, margin: 10 },
    },
    series: [
      {
        ...line,
        id: 'balance',
        name: '剩余电量',
        data: points,
        color: trendColor,
        lineStyle: { width: 2.4, cap: 'round' },
        areaStyle: {
          color: new graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: color.modifyAlpha(trendColor, 0.14) },
            { offset: 1, color: color.modifyAlpha(trendColor, 0) },
          ]),
        },
        markPoint: {
          silent: true,
          symbol: 'circle',
          symbolSize: 10,
          itemStyle: { color: trendColor, borderColor: 'white', borderWidth: 2 },
          label: { show: false },
          data: [{ coord: end }],
        },
        markLine: { silent: true, symbol: 'none', data: lines },
      },
      {
        ...line,
        id: 'forecast',
        name: '预计电量',
        data: forecast,
        color: forecastColor,
        lineStyle: { width: 2, type: [4, 5] },
      },
    ],
  }
})
</script>
<template>
  <VChart
    :option="option"
    :autoresize="{ throttle: 60 }"
    class="chart"
    role="img"
    aria-label="剩余电量曲线。实线为实际记录，虚线为预测，详细数值见下方及查询记录。"
  />
</template>

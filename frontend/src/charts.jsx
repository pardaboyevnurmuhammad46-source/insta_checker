import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { date, num, shortDate } from './ui'

const PINK = '#d6249f'
const VIOLET = '#6d28d9'
const AMBER = '#d97706'
const axis = { fontSize: 12, fill: '#6b7280' }

export function ViewsChart({ data, height = 240 }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="#eef0f4" vertical={false} />
        <XAxis dataKey="date" tickFormatter={shortDate} tick={axis} minTickGap={24} />
        <YAxis tickFormatter={num} tick={axis} width={56} />
        <Tooltip formatter={(v) => [num(v), "Ko'rishlar"]} labelFormatter={(d) => date(d, false)} />
        <Line type="monotone" dataKey="views" stroke={PINK} strokeWidth={2} dot={false} />
      </LineChart>
    </ResponsiveContainer>
  )
}

export function DailyPostsChart({ data, height = 240 }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="#eef0f4" vertical={false} />
        <XAxis dataKey="date" tickFormatter={shortDate} tick={axis} minTickGap={24} />
        <YAxis allowDecimals={false} tick={axis} width={40} />
        <Tooltip formatter={(v) => [v, 'Joylangan']} labelFormatter={(d) => date(d, false)} />
        <Bar dataKey="posts" fill={VIOLET} radius={[4, 4, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  )
}

export function TopUsersChart({ data }) {
  return (
    <ResponsiveContainer width="100%" height={Math.max(160, data.length * 34)}>
      <BarChart data={data} layout="vertical" margin={{ top: 0, right: 16, left: 8, bottom: 0 }}>
        <XAxis type="number" tickFormatter={num} tick={axis} />
        <YAxis type="category" dataKey="username" tick={axis} width={110} />
        <Tooltip formatter={(v) => [num(v), "Ko'rishlar"]} />
        <Bar dataKey="views" fill={PINK} radius={[0, 4, 4, 0]} />
      </BarChart>
    </ResponsiveContainer>
  )
}

// Bitta videoning har tekshiruvdagi views / like / comment
export function HistoryChart({ data }) {
  return (
    <ResponsiveContainer width="100%" height={260}>
      <LineChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="#eef0f4" vertical={false} />
        <XAxis dataKey="checked_at" tickFormatter={(v) => date(v).slice(0, 5)} tick={axis} minTickGap={24} />
        <YAxis yAxisId="v" tickFormatter={num} tick={axis} width={56} />
        <YAxis yAxisId="l" orientation="right" tickFormatter={num} tick={axis} width={44} />
        <Tooltip labelFormatter={(v) => date(v)} formatter={(v, n) => [num(v), n]} />
        <Legend />
        <Line yAxisId="v" name="Ko'rish" dataKey="views" stroke={PINK} strokeWidth={2} dot={false} />
        <Line yAxisId="v" name="Ko'rgan odamlar" dataKey="reach" stroke={PINK} strokeDasharray="4 3" strokeWidth={2} dot={false} />
        <Line yAxisId="l" name="Like" dataKey="likes" stroke={VIOLET} strokeWidth={2} dot={false} />
        <Line yAxisId="l" name="Comment" dataKey="comments" stroke={AMBER} strokeWidth={2} dot={false} />
      </LineChart>
    </ResponsiveContainer>
  )
}

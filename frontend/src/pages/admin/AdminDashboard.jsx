import { DailyPostsChart, TopUsersChart, ViewsChart } from '../../charts'
import { Async, Empty, Stat, num, useApi } from '../../ui'

function Period({ title, d }) {
  return (
    <div className="card">
      <div className="stat-label">{title}</div>
      <div className="period">
        <div><b>{num(d.logins)}</b><span>user kirdi</span></div>
        <div><b>{num(d.posts)}</b><span>video joylandi</span></div>
        <div><b>{num(d.checks)}</b><span>tekshiruv</span></div>
      </div>
    </div>
  )
}

export default function AdminDashboard() {
  const state = useApi('/api/admin/dashboard/')
  return (
    <>
      <h1>Bosh sahifa</h1>
      <Async state={state}>
        {(d) => {
          const c = d.cards
          return (
            <>
              <div className="cards">
                <Stat label="Userlar / faol" value={`${num(c.users)} / ${num(c.active_users)}`} hint="faol = Instagram ulangan" />
                <Stat label="Videolar / bugun" value={`${num(c.videos)} / ${num(c.today)}`} />
                <Stat label="O'chirilgan videolar" value={num(c.deleted)} tone={c.deleted ? 'danger' : ''} />
                <Stat label="Jami views" value={num(c.views)} tone="accent" />
                <Stat label="Ko'rgan odamlar" value={num(c.reach)} hint="reach — alohida odamlar" />
                <Stat label="Berilgan sovg'alar" value={num(c.prizes)} hint={`${num(c.prizes_sent)} tasi yuborilgan`} tone="prize" />
              </div>
              <div className="grid-2">
                <Period title="So'nggi 1 soat" d={d.last_hour} />
                <Period title="So'nggi 1 kun" d={d.last_day} />
              </div>
              <div className="grid-2">
                <div className="panel"><h2>Kunlik joylangan videolar</h2><DailyPostsChart data={d.daily_posts} /></div>
                <div className="panel"><h2>Umumiy views o'sishi</h2><ViewsChart data={d.views_growth} /></div>
              </div>
              <div className="panel">
                <h2>Top 10 user (views bo'yicha)</h2>
                {d.top_users.length ? <TopUsersChart data={d.top_users} /> : <Empty icon="📊" text="Hali ko'rishlar yo'q" />}
              </div>
            </>
          )
        }}
      </Async>
    </>
  )
}

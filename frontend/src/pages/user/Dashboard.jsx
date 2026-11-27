import { Link } from 'react-router-dom'
import { useAuth } from '../../auth'
import { ViewsChart } from '../../charts'
import { Async, Empty, Stat, ago, num, useApi } from '../../ui'

export function SummaryView({ data, instagram }) {
  const c = data.cards
  const np = data.next_prize
  return (
    <>
      <div className="cards">
        <Stat label="Jami videolar" value={num(c.videos)} />
        <Stat label="Ko'rishlar" value={num(c.views)} tone="accent" />
        <Stat label="Ko'rgan odamlar" value={num(c.reach)} hint="reach — nechta alohida odam ko'rdi" />
        <Stat label="Like" value={num(c.likes)} />
        <Stat label="Comment" value={num(c.comments)} />
        <Stat label="Ulashish / saqlash" value={`${num(c.shares)} / ${num(c.saved)}`} />
        <Stat label="Obunachilar" value={num(c.followers)} />
        <Stat label="O'chirilgan videolar" value={num(c.deleted)} tone={c.deleted ? 'danger' : ''} />
        <Stat label="Olingan sovg'alar" value={num(c.prizes)} tone="prize" />
      </div>

      {np && (
        <div className="panel">
          <div className="row between">
            <b>Keyingi sovg'a: {num(np.target)} ko'rish</b>
            <span className="muted">{num(np.views)} / {num(np.target)} — yana {num(np.left)} ko'rish qoldi</span>
          </div>
          <div className="bar"><div style={{ width: `${Math.min(100, (np.views / np.target) * 100)}%` }} /></div>
        </div>
      )}

      <div className="panel">
        <div className="row between">
          <h2>Ko'rishlar o'sishi (30 kun)</h2>
          <span className="muted small">Statistika {ago(data.last_checked_at)} yangilandi</span>
        </div>
        <ViewsChart data={data.chart} />
      </div>
      {instagram === null && <p className="muted small">Instagram ulanmagan — statistika yig'ilmaydi.</p>}
    </>
  )
}

export default function Dashboard() {
  const { me } = useAuth()
  const state = useApi('/api/me/dashboard/')
  const ig = me?.instagram

  return (
    <>
      <div className="row between page-head">
        <div className="row">
          {ig?.profile_picture_url
            ? <img className="avatar" src={ig.profile_picture_url} alt="" />
            : <div className="avatar">{(ig?.username || me?.username || '?')[0].toUpperCase()}</div>}
          <div>
            <h1>{ig ? `@${ig.username}` : me?.username}</h1>
            <div className="muted small">{ig ? `${num(ig.followers_count)} obunachi` : 'Instagram ulanmagan'}</div>
          </div>
        </div>
        <Link className="btn" to="/upload">+ Video joylash</Link>
      </div>
      <Async state={state}>
        {(data) => (
          <>
            <SummaryView data={data} instagram={ig} />
            {data.cards.videos === 0 && (
              <Empty icon="🎬" text="Hali video joylamagansiz" action={<Link className="btn" to="/upload">Video joylash</Link>} />
            )}
          </>
        )}
      </Async>
    </>
  )
}

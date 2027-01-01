import { useState } from 'react'
import { Check, RotateCcw } from 'lucide-react'
import { defaults, intro, niches, zones, type Profile } from './reception'
export function Preferences({
  profile,
  index,
  save,
}: {
  profile: Profile
  index: number
  save: (p: Profile) => void
}) {
  const [p, set] = useState(profile)
  const [notice, announce] = useState('')
  const update = (key: keyof Profile, value: string | number | boolean) => {
    set({ ...p, [key]: value })
    announce('')
  }
  const field = (key: keyof Profile, title: string, choices?: string[]) => {
    const value = p[key]
    return (
      <label key={key}>
        {title}
        {typeof value === 'boolean' ? (
          <input type="checkbox" checked={value} onChange={(e) => update(key, e.target.checked)} />
        ) : choices ? (
          <select
            value={value}
            onChange={(e) =>
              update(key, typeof value === 'number' ? +e.target.value : e.target.value)
            }
          >
            {choices.map((c) => (
              <option key={c} value={c}>
                {c.replace('America/', '').replaceAll('_', ' ')}
              </option>
            ))}
          </select>
        ) : (
          <input
            required
            pattern={key === 'zip' ? '[0-9]{5}(, *[0-9]{5})*' : '.*\\S.*'}
            title={key === 'zip' ? 'Use five-digit ZIP codes separated by commas' : 'Enter a value'}
            maxLength={key === 'name' ? 36 : 180}
            value={value}
            onChange={(e) => update(key, e.target.value)}
          />
        )}
      </label>
    )
  }
  return (
    <form
      className="prefs"
      onSubmit={(e) => {
        e.preventDefault()
        save(p)
        announce('Applied. Start a new demo chat to see the updated introduction.')
      }}
    >
      <section className="panel">
        <h2>Business profile</h2>
        <p>
          {niches[index].industry} · Use fictional details only. Changes apply to this business.
        </p>
        <div className="fields">
          {field('name', 'Business name')}
          {field('city', 'City and state')}
          {field('zip', 'Service ZIP codes')}
          {field('zone', 'Time zone', zones)}
          {field('hours', 'Hours shown to customers')}
          {field('duration', 'Visit length in minutes', ['30', '60', '90', '120'])}
          {field('services', 'Services')}
          {field('staff', 'Assigned dispatcher')}
          <label>
            Accent color
            <select value={p.color} onChange={(e) => update('color', e.target.value)}>
              {['Forest', 'Ocean', 'Plum', 'Rust'].map((name, i) => (
                <option key={name} value={['#064932', '#164f77', '#5f4384', '#8a3e1c'][i]}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          {field('alert', 'Handoff alert', ['Dashboard + email preview', 'Dashboard only'])}
        </div>
        <h2>AI receptionist</h2>
        <p>Every greeting introduces the assistant and offers a human handoff.</p>
        <div className="fields">
          {field('assistant', 'Assistant name')}
          {field('tone', 'Opening tone', ['Friendly', 'Professional', 'Concise'])}
          {field('greeting', 'Opening question')}
          {field('question', 'Job details to ask for')}
          {field('price', 'Approved pricing answer')}
          {field('callback', 'Callback prompt')}
          {field('faq', 'Custom FAQ (exact question)')}
          {field('answer', 'Approved FAQ answer')}
          {field('flag', 'Extra handoff keywords, comma separated')}
          {field('after', 'After-hours response')}
          {field('offline', 'Simulate after hours')}
          {field('reminder', 'Allow one reminder before a reply')}
        </div>
      </section>
      <section className="panel preview">
        <h2>Customer preview</h2>
        <div className="phone">
          <strong>{p.name}</strong>
          <small>Messages · Demo</small>
          <div>{intro(p)}</div>
          <div className="out">How much does it cost?</div>
          <div>{p.price}</div>
        </div>
        <p>
          Staff requests, complaints and complex issues pause automation. Opt-outs block replies.
        </p>
        <button className="primary" style={{ background: p.color }}>
          <Check />
          Save settings
        </button>
        <button
          type="button"
          onClick={() => {
            set(defaults[index])
            announce('Defaults loaded. Save to apply.')
          }}
        >
          <RotateCcw />
          Restore defaults
        </button>
        <small role="status">
          {notice || 'Customize each business separately. Use sample information only.'}
        </small>
      </section>
    </form>
  )
}

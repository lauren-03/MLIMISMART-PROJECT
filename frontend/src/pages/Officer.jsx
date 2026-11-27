// Extension officer dashboard.
//
// The officer is an agricultural professional, not a system administrator.
// This screen gives them the three things a field visit cannot: the whole
// caseload of advice the system has issued, the aggregated pattern of what
// farmers are asking across every grower at once, and a way to record
// whether each piece of advice was agronomically right.
import { useCallback, useEffect, useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'

import { api, errorMessage } from '../api/client'
import { ErrorBox, Footer, PageHeader, Spinner, StatTile } from '../components/Shared'
import { useApp } from '../context/AppContext'

const TABS = ['review', 'topics', 'farmers', 'harvests']

const VERDICTS = [
  { key: 'correct', label: 'Correct', tone: 'success' },
  { key: 'partly_correct', label: 'Partly correct', tone: 'warning' },
  { key: 'incorrect', label: 'Incorrect', tone: 'danger' },
]

export default function Officer() {
  const { language } = useApp()
  const [tab, setTab] = useState('review')
  const [summary, setSummary] = useState(null)
  const [queue, setQueue] = useState([])
  const [topics, setTopics] = useState(null)
  const [farmers, setFarmers] = useState([])
  const [harvests, setHarvests] = useState([])
  const [showReviewed, setShowReviewed] = useState(false)
  const [notes, setNotes] = useState({})
  const [saving, setSaving] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const load = useCallback(() => {
    setLoading(true)
    Promise.all([
      api.get('/officer/summary'),
      api.get('/officer/queue', { params: { reviewed: showReviewed } }),
      api.get('/officer/topics'),
      api.get('/officer/farmers'),
      api.get('/officer/harvests'),
    ])
      .then(([s, q, t, f, h]) => {
        setSummary(s.data)
        setQueue(q.data)
        setTopics(t.data)
        setFarmers(f.data)
        setHarvests(h.data)
        setError(null)
      })
      .catch((err) => setError(errorMessage(err)))
      .finally(() => setLoading(false))
  }, [showReviewed])

  useEffect(load, [load])

  // Submitting a verdict removes the item from the queue straight away, so
  // the officer always sees what is still outstanding.
  const submitReview = async (responseId, verdict) => {
    const note = (notes[responseId] || '').trim()
    if (verdict !== 'correct' && !note) {
      setError('Say what was wrong before marking advice as not correct.')
      return
    }
    setSaving(responseId)
    try {
      await api.post(`/officer/review/${responseId}`, { verdict, note })
      setQueue((items) => items.filter((i) => i.response_id !== responseId))
      setNotes((n) => ({ ...n, [responseId]: '' }))
      const refreshed = await api.get('/officer/summary')
      setSummary(refreshed.data)
      setError(null)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setSaving(null)
    }
  }

  if (loading && !summary) return <Spinner label="Loading officer dashboard" />

  const agreement = summary?.officer_agreement_rate
  const agreementText = agreement === null || agreement === undefined
    ? 'not yet measured'
    : `${Math.round(agreement * 100)}%`

  return (
    <div className="container py-4">
      <PageHeader
        title="Extension officer dashboard"
        subtitle={language === 'ny'
          ? 'Onani uphungu umene MlimiSmart wapereka, ndipo tsimikizani ngati ndi wolondola.'
          : 'Review the advice MlimiSmart has given and record whether it was agronomically sound.'}
      />

      {error && <ErrorBox error={error} />}

      <div className="row g-3 mb-4">
        <div className="col-6 col-lg-3">
          <StatTile figure={summary?.active_farmers ?? 0}
                    caption="Active farmers" icon="people" />
        </div>
        <div className="col-6 col-lg-3">
          <StatTile figure={summary?.advice_awaiting_review ?? 0}
                    caption="Awaiting your review" icon="clipboard-check" />
        </div>
        <div className="col-6 col-lg-3">
          <StatTile figure={summary?.reviewed_by_me ?? 0}
                    caption="Reviewed by you" icon="check2-circle" />
        </div>
        <div className="col-6 col-lg-3">
          <StatTile figure={agreementText}
                    caption="Advice judged correct" icon="award" />
        </div>
      </div>

      <ul className="nav nav-pills mb-3">
        {TABS.map((name) => (
          <li className="nav-item" key={name}>
            <button type="button"
                    className={`nav-link ${tab === name ? 'active' : ''}`}
                    onClick={() => setTab(name)}>
              {name === 'review' ? 'Review advice'
                : name === 'topics' ? 'What farmers ask'
                  : name === 'farmers' ? 'My farmers' : 'Harvests'}
            </button>
          </li>
        ))}
      </ul>

      {/* ------------------------------------------------ review queue */}
      {tab === 'review' && (
        <>
          <div className="form-check form-switch mb-3">
            <input className="form-check-input" type="checkbox" id="showReviewed"
                   checked={showReviewed}
                   onChange={(e) => setShowReviewed(e.target.checked)} />
            <label className="form-check-label" htmlFor="showReviewed">
              Show advice I have already reviewed
            </label>
          </div>

          {queue.length === 0 && (
            <p className="text-muted">
              Nothing is waiting. Every piece of advice has been reviewed.
            </p>
          )}

          {queue.map((item) => (
            <div className="card mb-3" key={item.response_id}>
              <div className="card-body">
                <div className="d-flex justify-content-between align-items-start mb-2">
                  <div>
                    <span className="badge bg-secondary me-2">
                      {item.location || 'area not given'}
                    </span>
                    <span className="badge bg-light text-dark me-2">
                      {item.language === 'NY' ? 'Chichewa' : 'English'}
                    </span>
                    {item.urgency !== 'normal' && (
                      <span className="badge bg-warning text-dark">
                        {item.urgency}
                      </span>
                    )}
                  </div>
                  <small className="text-muted">
                    {item.asked_at ? new Date(item.asked_at).toLocaleString() : ''}
                  </small>
                </div>

                <p className="mb-1"><strong>Farmer asked:</strong> {item.question}</p>
                <p className="mb-2"><strong>System answered:</strong> {item.advice}</p>

                {item.weather_summary && (
                  <p className="small text-muted mb-1">
                    Weather at the time: {item.weather_summary}
                  </p>
                )}
                {item.reasoning && (
                  <details className="mb-2">
                    <summary className="small text-muted">
                      Why the system chose this
                    </summary>
                    <p className="small mb-0">{item.reasoning}</p>
                  </details>
                )}

                {item.verdict ? (
                  <p className="mb-0">
                    <strong>Your verdict:</strong> {item.verdict}
                    {item.note ? ` - ${item.note}` : ''}
                  </p>
                ) : (
                  <>
                    <textarea className="form-control form-control-sm mb-2"
                              rows={2}
                              placeholder="If this is wrong or incomplete, say what the farmer should have been told."
                              value={notes[item.response_id] || ''}
                              onChange={(e) => setNotes((n) => ({
                                ...n, [item.response_id]: e.target.value,
                              }))} />
                    <div className="d-flex gap-2">
                      {VERDICTS.map((v) => (
                        <button key={v.key} type="button"
                                className={`btn btn-sm btn-outline-${v.tone}`}
                                disabled={saving === item.response_id}
                                onClick={() => submitReview(item.response_id, v.key)}>
                          {v.label}
                        </button>
                      ))}
                    </div>
                  </>
                )}
              </div>
            </div>
          ))}
        </>
      )}

      {/* ------------------------------------------- what farmers ask */}
      {tab === 'topics' && topics && (
        <div className="card">
          <div className="card-body">
            <h5 className="card-title">
              What farmers asked in the last {topics.window_days} days
            </h5>
            <p className="text-muted small">
              {topics.total_questions} questions in total. This is the pattern
              across every grower at once, which a round of field visits cannot
              show.
            </p>
            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={topics.topics}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="topic" angle={-25} textAnchor="end" height={70}
                       interval={0} fontSize={11} />
                <YAxis allowDecimals={false} />
                <Tooltip />
                <Bar dataKey="count" fill="#1b7a3a" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* --------------------------------------------------- my farmers */}
      {tab === 'farmers' && (
        <div className="table-responsive">
          <table className="table table-sm align-middle">
            <thead>
              <tr>
                <th>Name</th><th>Area</th><th>Language</th>
                <th className="text-end">Questions</th><th>Last asked</th>
              </tr>
            </thead>
            <tbody>
              {farmers.map((f) => (
                <tr key={f.farmer_id}>
                  <td>{f.name}</td>
                  <td>{f.location || '-'}</td>
                  <td>{f.language === 'NY' ? 'Chichewa' : 'English'}</td>
                  <td className="text-end">{f.questions_asked}</td>
                  <td>{f.last_question
                    ? new Date(f.last_question).toLocaleDateString()
                    : 'never'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* ----------------------------------------------------- harvests */}
      {tab === 'harvests' && (
        <div className="table-responsive">
          <table className="table table-sm align-middle">
            <thead>
              <tr>
                <th>Area</th>
                <th className="text-end">Records</th>
                <th className="text-end">Green leaf (kg)</th>
              </tr>
            </thead>
            <tbody>
              {harvests.map((h) => (
                <tr key={h.location}>
                  <td>{h.location || '-'}</td>
                  <td className="text-end">{h.records}</td>
                  <td className="text-end">{h.total_kg.toFixed(1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {harvests.length === 0 && (
            <p className="text-muted">No harvests recorded in this period.</p>
          )}
        </div>
      )}

      <Footer />
    </div>
  )
}

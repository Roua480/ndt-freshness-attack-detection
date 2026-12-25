"""Run: streamlit run dashboard.py --server.address 127.0.0.1"""
import os
from collections import Counter
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import dashboard_data as data

st.set_page_config(page_title='EECE 499 | NDT Observatory', page_icon='◈', layout='wide')
st.title('NDT Observatory')
st.caption('EECE 499 · Synchronization freshness, availability and HTTP attack detection')
st.sidebar.header('Experiment viewer')
root = st.sidebar.text_input('Run directory root', os.environ.get('EECE499_RUNS_DIR', str(Path(__file__).parent/'runs')))
live = st.sidebar.toggle('Live refresh', value=False, help='Read local logs every 3 seconds. Does not start experiments or query Ditto.')
st.sidebar.caption('Read-only · No Ditto credentials · No model loading')
st.sidebar.info('Close the dashboard with Ctrl+C during formal experiments to avoid shared-VM resource overhead.')


@st.cache_data(show_spinner=False, max_entries=16)
def evaluate_completed(root, stamp):
    return data.final_evaluation(root, stamp)


def display_metrics(values):
    for column, (label, value) in zip(st.columns(len(values)), values.items()):
        column.metric(label, 'Unavailable' if value is None else f'{value:.3f}' if isinstance(value, float) else str(value))


def seconds(t, origin):
    return (t-origin)/1e9 if data.number(t) and data.number(origin) else None


def time_chart(rows, y, origin, timestamp, title, truth=None):
    points = [dict(time_s=seconds(r.get(timestamp), origin), value=r[y]) for r in rows
              if data.number(r.get(y)) and seconds(r.get(timestamp), origin) is not None]
    if not points:
        st.info('No logged data for '+title)
        return
    chart = alt.Chart(pd.DataFrame(points)).mark_line(point=True, interpolate='step-after').encode(
        x=alt.X('time_s:Q', title='Seconds from recorded measurement start (or first logged timestamp)'),
        y=alt.Y('value:Q', title=title), tooltip=['time_s:Q', 'value:Q'])
    if truth and data.number(truth.get('actualStartMonotonicNs')) and data.number(truth.get('actualEndMonotonicNs')):
        region = pd.DataFrame([dict(start=seconds(truth['actualStartMonotonicNs'], origin),
                                    end=seconds(truth['actualEndMonotonicNs'], origin))])
        shade = alt.Chart(region).mark_rect(opacity=.13, color='#d9534f').encode(x='start:Q', x2='end:Q')
        chart = shade+chart
    st.altair_chart(chart, width="stretch")


def snapshot_info(row, title):
    st.markdown('**'+title+'**')
    if not row:
        st.info('Unavailable')
        return
    st.dataframe(pd.DataFrame([dict(field=k, value=str(row[k])) for k in
        ('runId', 'streamId', 'sequenceId', 'initialized', 'detectorStatus', 'observationStartMonotonicNs',
         'observationEndMonotonicNs', 'readEndMonotonicNs', 'acceptedMonotonicNs') if k in row]), hide_index=True)
    st.caption('Timestamps are host monotonic nanoseconds, not wall-clock dates. Source observation timestamps for reads can be recovered from the collector by identity.')


@st.fragment(run_every=3 if live else None)
def viewer():
    runs = data.discover(root)
    if not runs:
        st.info('No experiment logs found. Select the runs directory in the sidebar. Live mode discovers newly created runs automatically.')
        return
    selected = st.selectbox('Experiment', runs, format_func=lambda p: p.name)
    d = data.load_run(selected)
    state = data.disposition(d)
    final, reason = None, None
    if state == 'Completed' and not d['warnings']:
        final, reason = evaluate_completed(str(selected), data.signature(selected))
        if reason:
            state = 'Invalid for final evaluation'
    st.subheader(selected.name)
    st.caption('Status: '+state+' · '+('Auto-refresh every 3 s' if live else 'Historical view / refresh paused'))
    if d['warnings']:
        st.warning('Provisional preview: '+ '; '.join(d['warnings'][:8]))
    tabs = st.tabs(['Network and Architecture', 'Telemetry and Digital Twin', 'Synchronization and Freshness', 'Attack Detection'])
    with tabs[0]:
        st.subheader('Application network')
        plan = d['manifest'].get('topology', {})
        if plan.get('links'):
            st.graphviz_chart(data.topology_dot(plan), width="stretch")
        else:
            st.info('Recorded topology unavailable; no topology is assumed.')
        st.caption('Solid links above are recorded Mininet application links. Legitimate and attack traffic traverse the gateway to the victim HTTP service.')
        st.subheader('Telemetry and inference paths')
        st.graphviz_chart(r'''digraph telemetry {
            rankdir=LR; node [shape=box, style="rounded,filled", fillcolor="#edf5fa", fontname="Arial"];
            counters [label="IoT / gateway counters"];
            server [label="Victim HTTP metrics"];
            collector [label="Host-side collector"];
            controller [label="Delivery controller\nInterval / holding delay / update loss"];
            twin [label="Eclipse Ditto\nSix telemetry Things", fillcolor="#dceeea"];
            observer [label="Host-side twin observer"];
            worker [label="Model worker"];
            counters -> collector [style=dashed, label="namespace commands"];
            server -> collector [style=dashed, label="shared status file"];
            collector -> controller [label="local queue"];
            controller -> twin [color="#2463a5", label="REST publication"];
            twin -> observer [color="#2463a5", label="REST read responses"];
            observer -> worker [dir=both, label="service_A / predictions\nJSON pipes"];
        }''', width="stretch")
        st.caption('Implementation path, not additional network links. Fog/central roles share host resources. Ditto endpoint and Docker placement are not attested by these logs; no credentials or endpoints are queried.')
    with tabs[1]:
        choices = data.entities(d)
        if not choices:
            st.info('No telemetry records available yet.')
        else:
            stream = st.selectbox('Monitored entity', choices, index=choices.index('service_A') if 'service_A' in choices else 0)
            source = st.radio('Twin evidence', ['Observed twin read', 'Confirmed accepted publication'], horizontal=True)
            collected = data.latest([r for r in data.matching(d, 'collector', stream) if r.get('kind') == 'observation'], 'observationEndMonotonicNs')
            twin, provenance = data.twin_snapshot(d, stream, source)
            st.caption(provenance)
            left, right = st.columns(2)
            with left: snapshot_info(collected, 'Latest collected observation')
            with right: snapshot_info(twin, source)
            cvalues = (collected or {}).get('values') or {}
            tvalues = (twin or {}).get('values') or {}
            features = data.feature_contract() if stream == 'service_A' else []
            fields = sorted(set(cvalues)|set(tvalues))
            st.dataframe(pd.DataFrame([{'Measurement': k, 'Collected': cvalues.get(k), 'Twin evidence': tvalues.get(k),
                                       'Usage': 'Evaluator feature contract' if k in features else 'Monitoring only / not in evaluator contract'} for k in fields]), hide_index=True)
            st.caption('Usage comes from the current evaluator FEATURES metadata, not hardcoded model inputs. The live worker feature contract is not recorded per trial; exact historical consumed features cannot be attested. Names retain logged units (counts, rates, bytes or seconds); no conversion is inferred.')
            numeric = [k for k in fields if data.number(cvalues.get(k)) or data.number(tvalues.get(k))]
            if numeric:
                metric = st.selectbox('Measurement history', numeric)
                history = []
                for source_name, records, time_key in [('Collected', data.matching(d, 'collector', stream), 'observationEndMonotonicNs'),
                                                       ('Observed twin', data.matching(d, 'reads', stream), 'readEndMonotonicNs')]:
                    for row in records:
                        value = (row.get('values') or {}).get(metric)
                        t = seconds(row.get(time_key), d['origin'])
                        if data.number(value) and t is not None:
                            history.append(dict(time_s=t, value=value, source=source_name))
                if history:
                    st.altair_chart(alt.Chart(pd.DataFrame(history)).mark_line(point=True).encode(
                        x=alt.X('time_s:Q', title='Relative time (s)'), y='value:Q', color='source:N', tooltip=['time_s', 'value', 'source']), width="stretch")
            outcomes = data.sync_summary(d, stream)['outcomes']
            st.write('Logged update outcomes', outcomes)
    with tabs[2]:
        st.subheader('Configured synchronization conditions')
        config = d['manifest'].get('config', {})
        labels = {'sample_interval':'Nominal observation interval (s)', 'update_interval':'Update interval (s)',
                  'read_interval':'Nominal detector read interval (s)', 'delay':'Configured holding delay (s)', 'loss':'Configured update-loss probability'}
        st.dataframe(pd.DataFrame([{'Setting': label, 'Value': config.get(k, 'Unavailable')} for k, label in labels.items()]), hide_index=True)
        st.caption('The nominal observation interval is the configured sample interval; actual window durations are logged separately. Conditions apply before REST publication, not to Mininet packets or physical propagation.')
        scope = st.radio('Update accounting', ['All streams', 'service_A'], horizontal=True)
        summary = data.sync_summary(d, None if scope == 'All streams' else 'service_A')
        display_metrics({k.title(): summary[k] for k in ('collected', 'queued', 'accepted', 'dropped')})
        display_metrics({'Realized selected-update loss': summary['realizedLoss'], 'Accepted JSON payload (bytes)':summary['acceptedPayloadBytes']})
        st.caption('Realized loss = configured_drop / (queued + configured_drop). Unselected/superseded observations are not counted as loss. Payload excludes HTTP/TCP headers, reads and setup; it is not total bandwidth.')
        st.write('All logged delivery outcomes', summary['outcomes'])
        windows = [dict(r, window_s=r['windowDurationNs']/1e9) for r in data.matching(d, 'collector', 'service_A') if data.number(r.get('windowDurationNs'))]
        with st.expander('Actual service observation windows'):
            time_chart(windows, 'window_s', d['origin'], 'observationEndMonotonicNs', 'Actual window duration (s)')
        st.subheader('service_A freshness and availability')
        fresh = final or data.preview_freshness(d)
        st.caption('Validated evaluator output' if final else 'Provisional log preview; final metrics withheld until strict evaluation passes.')
        display_metrics({'Mean decision age (s)':fresh.get('meanAgeSeconds'), 'Maximum (s)':fresh.get('maxAgeSeconds'),
                         '95th percentile (s)':fresh.get('p95AgeSeconds'), 'Decision availability':fresh.get('availability')})
        ages = [dict(r, age_s=r['decisionObservationAgeNs']/1e9) for r in data.decisions(d) if data.number(r.get('decisionObservationAgeNs'))]
        time_chart(ages, 'age_s', d['origin'], 'decisionEndMonotonicNs', 'Observation age at decision (s)')
        st.caption('Repeated snapshots remain separate decisions. Age is conditional on executed decisions; availability is executed service decisions / logged service read attempts, not full nominal time coverage.')
    with tabs[3]:
        newest = data.latest(data.matching(d, 'reads', 'service_A'), 'readEndMonotonicNs', 'readStartMonotonicNs') or {}
        prediction = newest.get('prediction') if newest.get('kind') == 'twin_model_decision' else None
        st.subheader('Latest logged outcome: '+{0:'Normal', 1:'Attack'}.get(prediction, 'Unavailable'))
        st.caption('Last recorded observation only; this is not a guarantee of current network state. Paused/stopped logging does not generate new predictions.')
        display_metrics({'Decision monotonic timestamp (ns)':str(newest.get('decisionEndMonotonicNs', 'Unavailable')),
                         'Source observation age (s)':newest.get('decisionObservationAgeNs')/1e9 if data.number(newest.get('decisionObservationAgeNs')) else None})
        truth = d['truth'] if d['meta'].get('mode') == 'attack' or d['truth'].get('mode') == 'attack' else None
        time_chart(data.decisions(d), 'prediction', d['origin'], 'decisionEndMonotonicNs', 'Prediction (0 normal, 1 attack)', truth)
        st.caption('Red shading: independently recorded attack interval.' if truth else 'Independent attack interval unavailable or not applicable; no ground truth inferred from predictions.')
        reasons = d['result'].get('invalidTrialReasons', [])
        if reasons: st.error('Recorded invalidation: '+'; '.join(map(str, reasons)))
        if reason: st.error('Final evaluation rejected: '+reason)
        if final:
            outcome = final['attackEvent']
            display_metrics({'Attack-event outcome':outcome['outcome'], 'First detection delay (s)':outcome['firstDetectionSeconds']})
            which = st.radio('Classification reference', ['Current state at decision completion', 'Source observation window'], horizontal=True)
            m = final['currentState' if which.startswith('Current') else 'sourceWindow']
            display_metrics({'Precision':m['precision'], 'Recall':m['recall'], 'F1':m['F1'], 'False-positive rate':m['FPR']})
            st.dataframe(pd.DataFrame([[m['TN'],m['FP']],[m['FN'],m['TP']]], index=['Actual normal','Actual attack'], columns=['Predicted normal','Predicted attack']))
            st.caption('Source-window evaluation excludes attack-closure-straddling windows and retains repeated predictions. Current-state evaluation counts stale post-attack positives as false positives. Each trial attack has one event outcome.')
            st.write('False-positive types', final['falsePositiveTypes'])
            st.write('Unavailable service reads', final['unavailableReadOutcomes'])
        else:
            st.info('Final attack-event and classification metrics are unavailable until this completed trial passes evaluate_experiment.evaluate(). No alternate classifier metrics are calculated.')
            st.write('Unavailable service reads (preview)', dict(Counter(r.get('detectorStatus', r.get('kind')) for r in data.matching(d, 'reads', 'service_A') if r.get('kind') != 'twin_model_decision')))
        st.write('Integration evidence', {k:d['result'].get(k, 'Unavailable') for k in
                 ('integrationPassed','detectorInitialized','modelExecuted','modelDecisionCount','collectionErrors','workerErrors')})


viewer()


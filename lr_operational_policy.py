"""Predeclared offline event attribution. No fitting or data I/O."""
from statistics import median

POLICY=dict(version=1,horizon_seconds=60,clock='original shared monotonic_ns',
    A='Classification-eligible source-positive groups; identical to prior RF analysis.',
    B='All completed validation groups, including attack-closure-straddling groups.',
    association=['same validation trial','window_start < actual_attack_end and window_end > actual_attack_start',
                 'at least one constituent service sourceStatusEnd in [attack_start, attack_end), no later than window end, with incomplete_http_requests > 0',
                 'attack_start <= feature_available <= attack_start + 60 seconds'],
    timing='First attributable prediction=1 ordered by feature_available, window_end, sample_id.',
    active='feature_available < actual_attack_end',late='actual_attack_end <= feature_available <= horizon_end',
    denominators='All nine actual validation attacks; no event removed for zero opportunities or incomplete window coverage.',
    limits=['Witness verifies attack-period incomplete service activity, not causal responsibility for the model prediction.',
            'Aggregated telemetry cannot identify the particular connection causing a prediction.',
            'Measured/source/completed-window horizon coverage are reported separately.',
            'No feature-ready offline delay is live NDT, polling, inference-completion or synchronization latency.'])


def augment_policy_a(records,summary):
    out=[]
    for record in records:
        row=dict(record)
        row['outcome']='missed' if not row['detected'] else 'active' if row['first_positive_feature_available_ns']<row['attack_end_ns'] else 'late'
        out.append(row)
    result=dict(summary,active_events=sum(r['outcome']=='active' for r in out),
                late_events=sum(r['outcome']=='late' for r in out),missed_events=sum(r['outcome']=='missed' for r in out))
    return out,result


def operational_events(events,rows,predictions,sources,horizon_seconds=60,split='validation'):
    actual=[e for e in events if e['split']==split and e['actual_attack_event']]
    if len(actual)!=9:raise ValueError('All nine validation attacks must remain present')
    output=[]
    for event in actual:
        identity=event['trial_id'];truth=event['ground_truth']
        start,end=truth['actualStartMonotonicNs'],truth['actualEndMonotonicNs'];deadline=start+int(horizon_seconds*1e9)
        source=sources[identity];obs=source['observations'];trial_rows=[r for r in rows if r['trial_id']==identity]
        candidates=[];unrelated_positives=unwitnessed_positives=after_horizon=0
        used=set()
        for row,prediction in zip(rows,predictions):
            if row['trial_id']!=identity:continue
            ids=row['source_sequence_ids'];used.update(ids)
            left,right=int(row['window_start_ns']),int(row['window_end_ns']);ready=int(row['feature_available_ns'])
            if right>ready:raise ValueError('Invalid group readiness')
            overlap=left<end and right>start
            witnesses=[i for i in ids if start<=obs[i]['sourceStatusEndMonotonicNs']<end and
                       obs[i]['sourceStatusEndMonotonicNs']<=right and obs[i]['observationEndMonotonicNs']<=right and
                       obs[i]['values']['incomplete_http_requests']>0]
            if not overlap:
                unrelated_positives+=int(prediction==1);continue
            if not witnesses:
                unwitnessed_positives+=int(prediction==1);continue
            if ready>deadline:
                after_horizon+=1;continue
            candidates.append(dict(sample_id=row['sample_id'],window_start_ns=left,window_end_ns=right,
                feature_available_ns=ready,prediction=int(prediction),classification_eligible=row['classification_eligible'],
                witness_sequence_ids=witnesses))
        positives=[r for r in candidates if r['prediction']==1]
        first=min(positives,key=lambda r:(r['feature_available_ns'],r['window_end_ns'],r['sample_id'])) if positives else None
        outcome='missed' if first is None else 'active' if first['feature_available_ns']<end else 'late'
        tail=[r for i,r in obs.items() if i not in used]
        latest=max(int(r['feature_available_ns']) for r in trial_rows)
        output.append(dict(trial_id=identity,category=event['category'],attack_start_ns=start,attack_end_ns=end,
            horizon_end_ns=deadline,qualifying_windows=len(candidates),covered=bool(candidates),detected=bool(first),outcome=outcome,
            first_positive_sample_id=first['sample_id'] if first else None,
            first_positive_window_end_ns=first['window_end_ns'] if first else None,
            first_positive_feature_available_ns=first['feature_available_ns'] if first else None,
            first_positive_classification_eligible=first['classification_eligible'] if first else None,
            first_positive_witness_sequences=first['witness_sequence_ids'] if first else [],
            window_end_delay_seconds=(first['window_end_ns']-start)/1e9 if first else None,
            feature_available_delay_seconds=(first['feature_available_ns']-start)/1e9 if first else None,
            measurement_horizon_complete=source['measurement_end_ns']>=deadline,
            source_horizon_complete=max(r['observationEndMonotonicNs'] for r in obs.values())>=deadline,
            completed_window_horizon_complete=latest>=deadline,last_completed_feature_ready_ns=latest,
            discarded_tail_overlaps_attack=any(r['observationStartMonotonicNs']<end and r['observationEndMonotonicNs']>start for r in tail),
            unrelated_positive_groups_not_attributed=unrelated_positives,
            overlapping_unwitnessed_positive_groups_not_attributed=unwitnessed_positives,
            qualifying_overlap_groups_after_deadline=after_horizon,qualifying_window_evidence=candidates,
            miss_reason=None if first else 'no_attributable_completed_window' if not candidates else 'conditional_classifier_miss'))
    n=len(output);covered=sum(r['covered'] for r in output);detected=sum(r['detected'] for r in output)
    hits=[r for r in output if r['detected']]
    summary=dict(total_attack_events=n,covered_attack_events=covered,zero_coverage_events=n-covered,detected_events=detected,
        source_window_coverage=covered/n,conditional_detector_event_recall=detected/covered if covered else None,
        end_to_end_offline_event_recall=detected/n,active_events=sum(r['outcome']=='active' for r in output),
        late_events=sum(r['outcome']=='late' for r in output),missed_events=sum(r['outcome']=='missed' for r in output),
        median_window_end_delay_seconds=median(r['window_end_delay_seconds'] for r in hits) if hits else None,
        median_feature_available_delay_seconds=median(r['feature_available_delay_seconds'] for r in hits) if hits else None,
        delay_denominator_detected_events=len(hits),incomplete_measurement_horizons=sum(not r['measurement_horizon_complete'] for r in output),
        incomplete_source_horizons=sum(not r['source_horizon_complete'] for r in output),
        incomplete_completed_window_horizons=sum(not r['completed_window_horizon_complete'] for r in output),
        attacks_overlapping_discarded_tails=sum(r['discarded_tail_overlaps_attack'] for r in output))
    return output,summary

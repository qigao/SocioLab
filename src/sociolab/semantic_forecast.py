"""Synthetic, receipt-bound forecasts using independent declared outcome journals.

Keep saved semantic-panel features at their issued versions. Train only on
past outcome records and score separately on explicitly selected later receipts.
"""
from copy import deepcopy
from importlib.metadata import version
from math import fsum, isfinite, sqrt
import warnings

import numpy as np

from .behavior_forecast import _condition_number, _errors, _predictions, _runtime
from .events import EventDataset, parse_time
from .journal_forecast import _behavior_at, _prefix as outcome_prefix
from .journal_evaluation import _future_stream_gate, _target_ancestry_gate
from .semantic_llm import _digest
from .semantic_panel import (_verify_plan as verify_panel_plan, verify_semantic_panel,
    _aligned_source_layer_series)
from .semantic_multilayer_structure import _cohort
from . import observation_protocol as observation_protocol
from .observation_alignment import (CrossStoreAlignmentConsumer, _bind, _clock_alignment,
    _forecast_point_series)
from . import forecast_trees as trees

UTC = {"kind": "utc"}
PLAN = "sociolab.semantic-forecast-plan.v5"
FORECAST = "sociolab.semantic-forecast-artifact.v5"
MODELS = {
    "persistence": ("own_lag",),
    "own_lag_ols": ("intercept", "own_lag"),
    "language_ols": ("intercept", "own_lag", "selected_topic_expression_count"),
    "language_network_ols": ("intercept", "own_lag", "selected_topic_expression_count",
                             "coattendance_neighbors"),
}


REGULARIZED = {
    "ridge":{"algorithm":"sklearn.linear_model.Ridge",
        "parameters":{"alpha":1.0,"solver":"svd","fit_intercept":True}},
    "lasso":{"algorithm":"sklearn.linear_model.Lasso",
        "parameters":{"alpha":0.1,"fit_intercept":True,"max_iter":10000,
            "tol":1e-8,"selection":"cyclic"}},
    "elastic_net":{"algorithm":"sklearn.linear_model.ElasticNet",
        "parameters":{"alpha":0.1,"l1_ratio":0.5,"fit_intercept":True,"max_iter":10000,
            "tol":1e-8,"selection":"cyclic"}},
}


CANDIDATES={**{name:{**spec,"preprocessing":"TRAINING_ONLY_STANDARD_SCALER_UNPENALIZED_INTERCEPT"}
    for name,spec in REGULARIZED.items()},**trees.TREE_MODELS}


def _candidate_models(models,algorithms):
    """Freeze a same-column algorithm comparison; no search on held-out data."""
    if type(algorithms) is not list or any(type(a) is not str or a not in CANDIDATES
            for a in algorithms) or len(set(algorithms))!=len(algorithms):
        raise ValueError("explicit distinct registered candidate algorithms required")
    base=next(reversed(models))
    candidates={}
    for key in CANDIDATES:
        if key not in algorithms:
            continue
        name=base.removesuffix("_ols")+"_"+key
        candidates[name]={"baseline":base,**deepcopy(CANDIDATES[key])}
    return candidates


def _forecast_runtime(plan):
    runtime=_runtime()
    if plan["candidate_models"]:
        runtime.update(sklearn=version("scikit-learn"),scipy=version("scipy"))
    return runtime


def _fields(value, names, label):
    if type(value) is not dict or set(value) != set(names.split()):
        raise ValueError("invalid " + label + " fields")


def _check_hash(value, field):
    if type(value) is not dict or value.get(field) != _digest({k: v for k, v in value.items() if k != field}):
        raise ValueError("digest mismatch: " + field)


def _text(value, label):
    if type(value) is not str or not value.strip() or value.strip() != value:
        raise ValueError("nonempty trimmed " + label + " required")


def _source(value):
    _fields(value, "system attribute minimum maximum measurement_reference", "outcome source")
    for field in ("system", "attribute", "measurement_reference"):
        _text(value[field], field)
    low, high = value["minimum"], value["maximum"]
    if type(low) is not int or type(high) is not int or low < 0 or not 1 <= high-low <= 99:
        raise ValueError("outcome scale requires 2 to 100 declared nonnegative integer levels")
    return deepcopy(value)


def _source_feature(value):
    if value is None:
        return None
    _fields(value,"layer state_directions","aligned source feature")
    if value["layer"] not in ("cooperation","trust","communication","conflict"):
        raise ValueError("one independently declared source layer required")
    directions=value["state_directions"]
    if (type(directions) is not dict or set(directions)!={"cooperation","trust"} or
            any(type(v) is not bool for v in directions.values())):
        raise ValueError("explicit cooperation and trust direction required")
    return deepcopy(value)


def _r5_feature(dataset,panel_plan,source,value):
    if value is None:
        return None
    _fields(value,"frozen binding measure","R5 forecast feature")
    if value["measure"] not in ("ordinal_behavior","incoming_degree","outgoing_degree"):
        raise ValueError("one registered R5 point measure required")
    protocol,_=observation_protocol._replay(value["frozen"])
    if protocol["origin"]!="synthetic":
        raise ValueError("R5 forecast features require a synthetic protocol")
    _bind(dataset,panel_plan,value["frozen"],value["binding"])
    if source["system"] in (protocol["relation"]["source_system"],protocol["behavior"]["source_system"]):
        raise ValueError("outcome system must be separate from both R5 measurement systems")
    if parse_time(protocol["registered_at"],UTC)>parse_time(panel_plan["registration"]["registered_at"],UTC):
        raise ValueError("R5 protocol registration must be available at forecast registration")
    return deepcopy(value)


def _model_features(source_feature,r5_feature):
    models={name:list(fields) for name,fields in MODELS.items()}
    if source_feature is not None:
        models["source_ols"]=models["own_lag_ols"]+["aligned_source_value"]
        models["language_network_source_ols"]=models["language_network_ols"]+["aligned_source_value"]
    if r5_feature is not None:
        models["r5_ols"]=models["own_lag_ols"]+["r5_point_value"]
        models["language_network_r5_ols"]=models["language_network_ols"]+["r5_point_value"]
        if source_feature is not None:
            models["language_network_source_r5_ols"]=models["language_network_source_ols"]+["r5_point_value"]
    return models


def _outcome_context(dataset, outcomes, actors, source, cutoff, as_of, journal_cutoff):
    if (not isinstance(outcomes, EventDataset) or outcomes.origin != "synthetic" or
            outcomes.dataset_id == dataset.dataset_id or outcomes.clock != dataset.clock):
        raise ValueError("separate synthetic outcome journal with matching source clock required")
    if type(cutoff) is not int:
        raise ValueError("explicit outcome receipt cutoff required")
    context = outcome_prefix(outcomes, cutoff)
    instant = parse_time(as_of, UTC)
    if cutoff and parse_time(outcomes.records[cutoff-1]["recorded_at"], UTC) > instant:
        raise ValueError("outcome receipts unavailable at declared origin")
    if any(r["source"]["system"] == source["system"] for r in dataset.records[:journal_cutoff]):
        raise ValueError("declared outcome system must be separate from selected feature journal sources")
    for record in context["receipt_records"]:
        if record["kind"] not in ("entity.observed", "identity.mapped", "actor.attribute.observed"):
            raise ValueError("outcome journal admits only identity and attribute observations")
        if record["kind"] == "actor.attribute.observed" and record["source"]["system"] != source["system"]:
            raise ValueError("outcome attributes must belong to the declared separate source system")
    _cohort(outcomes, cutoff, actors)
    return context


def _behavior_spec(actors, source, cutoff, target_at):
    return {"actors": actors, "knowledge_cutoff": cutoff, "target_at": target_at,
        "behavior_source": {"system": source["system"], "attribute": source["attribute"]},
        "forecast_specification": {"behavior": {"minimum": source["minimum"], "maximum": source["maximum"]}}}


def _plan(dataset, store, panel_plan, outcomes, *, outcome_source, action,
          initial_history_waves, registration_outcome_cutoff, source_feature,r5_feature,candidate_algorithms):
    verify_panel_plan(dataset, store, panel_plan)
    source = _source(outcome_source)
    source_feature = _source_feature(source_feature)
    r5_feature=_r5_feature(dataset,panel_plan,source,r5_feature)
    if (source_feature is not None and r5_feature is not None and
            source_feature["state_directions"]!=r5_feature["binding"]["state_directions"]):
        raise ValueError("source and R5 direction declarations must agree")
    aligned_clock=None if r5_feature is None else _clock_alignment(dataset,r5_feature["binding"]["clock"])
    actors = panel_plan["settings"]["actors"]
    schedule = panel_plan["schedule"]
    if not 2 <= len(actors) <= 200:
        raise ValueError("forecast cohort requires 2 to 200 people")
    if type(initial_history_waves) is not int or not 3 <= initial_history_waves <= len(schedule)-2:
        raise ValueError("at least three history waves and two planned forecast folds required")
    if type(action) is not str or action not in panel_plan["settings"]["actions"]:
        raise ValueError("forecast action must be selected by the panel plan")
    if any(parse_time(a["end"], dataset.clock) != parse_time(b["start"], dataset.clock)
           for a,b in zip(schedule, schedule[1:])):
        raise ValueError("forecast schedule requires contiguous equal-duration waves")
    reg = panel_plan["registration"]
    ctx = _outcome_context(dataset, outcomes, actors, source, registration_outcome_cutoff,
        reg["registered_at"], reg["journal_cutoff"])
    first_target = schedule[initial_history_waves]["end"]
    _future_stream_gate(outcomes, _behavior_spec(actors, source, registration_outcome_cutoff, first_target))
    folds = []
    for i in range(initial_history_waves, len(schedule)):
        origin, target = schedule[i-1], schedule[i]
        target_utc=(aligned_clock(target["end"]) if aligned_clock is not None else
            parse_time(target["end"],dataset.clock) if dataset.clock["kind"]=="utc" else None)
        if target_utc is not None and target_utc<=parse_time(origin["as_of"],UTC):
            raise ValueError("UTC target must occur after its forecast origin")
        folds.append({"fold_id": target["wave_id"], "history_wave_count": i,
            "origin_wave_id": origin["wave_id"], "origin_as_of": origin["as_of"],
            "target_at": target["end"], "score_as_of": target["as_of"]})
    models=_model_features(source_feature,r5_feature)
    candidates=_candidate_models(models,candidate_algorithms)
    models.update({name:models[spec["baseline"]][:] for name,spec in candidates.items()})
    result = {"schema": PLAN, "profile": "SYNTHETIC_RESEARCH_ONLY",
        "panel_plan_hash": panel_plan["plan_hash"], "actors": actors,
        "outcome_source": source, "outcome_dataset": ctx["prefix_envelope"],
        "registration_outcome_cutoff": registration_outcome_cutoff,
        "registration_outcome_prefix_hash": ctx["prefix_content_hash"],
        "action": action, "initial_history_waves": initial_history_waves, "folds": folds,
        "source_feature":source_feature,"r5_feature":r5_feature,
        "candidate_algorithms":[a for a in CANDIDATES if a in candidate_algorithms],
        "candidate_models":candidates,"model_features":models,
        "outcome_independence": "SEPARATE_DECLARED_SOURCE_NOT_EXTERNALLY_VERIFIED",
        "primary_metric": "clipped_pooled_mae_all_planned_folds",
        "qualification_status": "NOT_ESTABLISHED"}
    result["plan_hash"] = _digest(result)
    return result


def freeze_semantic_forecast_plan(dataset, store, panel_plan, outcomes, *, outcome_source,
                                  action, initial_history_waves, source_feature=None,r5_feature=None,candidate_algorithms=None):
    """Freeze model features and all future folds against the initial prefixes."""
    reg = panel_plan["registration"]
    if len(dataset.records) != reg["journal_cutoff"] or len(store.records) != reg["observation_cutoff"]:
        raise ValueError("forecast registration requires exact panel registration prefixes")
    return _plan(dataset, store, panel_plan, outcomes, outcome_source=outcome_source,
        action=action, initial_history_waves=initial_history_waves,
        registration_outcome_cutoff=len(outcomes.records),source_feature=source_feature,r5_feature=r5_feature,
        candidate_algorithms=[] if candidate_algorithms is None else candidate_algorithms)


def _verify_plan(dataset, store, panel_plan, outcomes, plan):
    _check_hash(plan, "plan_hash")
    if plan.get("schema")!=PLAN:
        raise ValueError("unsupported semantic forecast plan")
    rebuilt = _plan(dataset, store, panel_plan, outcomes,
        outcome_source=plan["outcome_source"], action=plan["action"],
        initial_history_waves=plan["initial_history_waves"],
        registration_outcome_cutoff=plan["registration_outcome_cutoff"],source_feature=plan["source_feature"],
        r5_feature=plan["r5_feature"],candidate_algorithms=plan["candidate_algorithms"])
    if rebuilt != plan:
        raise ValueError("forecast plan does not replay exactly")


def _feature_values(wave, values, actors, action):
    rows = {r["actor_id"]: r for r in wave["features"]["rows"]}
    if set(rows) != set(actors):
        raise ValueError("issued feature roster differs from fixed cohort")
    return [{"intercept":1.0,"own_lag":float(values[a]),
        "selected_topic_expression_count":float(rows[a]["expression_actions"][action]["person_topic"]["selected_expression_count"]),
        "coattendance_neighbors":rows[a]["attendance"]["coattendance_neighbors"]} for a in actors]


def _matrix(rows, names):
    return [[row[name] for name in names] for row in rows]


def _wave_matrices(wave,values,plan,source_values,r5_values):
    """One wave of model columns; outcome revisions invalidate only affected rows."""
    rows=_feature_values(wave,values,plan["actors"],plan["action"])
    if source_values is not None:
        for row,value in zip(rows,source_values):
            row["aligned_source_value"]=value
    if r5_values is not None:
        for row,value in zip(rows,r5_values):
            row["r5_point_value"]=value
    # Same feature columns for matched candidate models, computed once.
    by_columns={}
    matrices={}
    for name,columns in plan["model_features"].items():
        key=tuple(columns)
        if key not in by_columns:
            by_columns[key]=_matrix(rows,columns)
        matrices[name]=by_columns[key]
    return matrices


def _history(dataset, store, panel_plan, panel, outcomes, plan, fold_id, cutoff,*,
        r5_path=None,r5_cursors=None,r5_issuance=None,r5_consumer=None):
    _verify_plan(dataset, store, panel_plan, outcomes, plan)
    r5=plan["r5_feature"]
    cache=None
    if r5_consumer is not None:
        if (not isinstance(r5_consumer,CrossStoreAlignmentConsumer) or r5 is None or
                r5_path is not None):
            raise ValueError("live forecast requires one bound R5 consumer, not an offline path")
        if r5_consumer._plan!=panel_plan or r5_consumer._binding!=r5["binding"]:
            raise ValueError("live R5 consumer differs from frozen forecast binding")
        cache=r5_consumer._analysis_cache
    saved = verify_semantic_panel(dataset, store, panel_plan, panel,_cache=cache)
    folds = [f for f in plan["folds"] if f["fold_id"] == fold_id]
    if len(folds) != 1:
        raise ValueError("fold must be in frozen forecast schedule")
    fold = folds[0]
    waves = saved["waves"]
    if len(waves) != fold["history_wave_count"] or waves[-1]["wave_id"] != fold["origin_wave_id"]:
        raise ValueError("forecast requires the exact issued history panel through its origin")
    if type(cutoff) is not int or cutoff < plan["registration_outcome_cutoff"]:
        raise ValueError("outcome history cutoff precedes registration")
    ctx = _outcome_context(dataset, outcomes, plan["actors"], plan["outcome_source"], cutoff,
        fold["origin_as_of"], waves[-1]["journal_cutoff"])
    spec = _behavior_spec(plan["actors"], plan["outcome_source"], cutoff, fold["target_at"])
    _future_stream_gate(outcomes, spec)
    r5_evidence=None
    if r5 is not None:
        if r5_cursors is None or (r5_path is None and r5_consumer is None):
            raise ValueError("explicit R5 store path or bound consumer and selected cursors required")
        if r5_consumer is None:
            r5_evidence,r5_series=_forecast_point_series(r5_path,dataset,panel_plan,saved,
                r5["binding"],r5_cursors,r5["measure"],issuance_cursor=r5_issuance)
        else:
            if r5_issuance is None and (len(dataset.records)!=waves[-1]["journal_cutoff"] or
                    len(store.records)!=waves[-1]["observation_cutoff"]):
                raise ValueError("issue from the exact feature journal and sidecar origin prefixes")
            r5_evidence,r5_series=r5_consumer._forecast_series(dataset,saved,r5_cursors,r5["measure"],
                issuance_cursor=r5_issuance)
        if parse_time(r5_evidence["issuance_as_of"],UTC)>parse_time(fold["origin_as_of"],UTC):
            raise ValueError("R5 issuance head is unavailable at forecast origin")
    elif r5_path is not None or r5_cursors is not None or r5_issuance is not None:
        raise ValueError("R5 inputs require a registered R5 feature")
    source_feature=plan["source_feature"]
    aligned=None
    if source_feature is not None:
        aligned,source_series=_aligned_source_layer_series(dataset,panel_plan,saved,
            state_directions=source_feature["state_directions"],cache=cache)
    matrices, evidence, labels = [], [], []
    for i,wave in enumerate(waves):
        # Resolve outcome facts and identities at the requested history
        # cutoff every time, including revisions; never reuse stale labels.
        values, refs = _behavior_at(outcomes, spec, wave["window"]["end"], ctx)
        label=[float(values[a]) for a in plan["actors"]]
        source_values=None if aligned is None else source_series[i][source_feature["layer"]]
        r5_values=None if r5_evidence is None else r5_series[i]
        def compute():
            return _wave_matrices(wave,values,plan,source_values,r5_values)
        signature=(plan["plan_hash"],wave["wave_hash"],label,source_values,r5_values)
        matrices.append(compute() if cache is None else cache.remember(
            ("forecast_matrix_wave",wave["wave_id"]),signature,compute))
        labels.append(label)
        evidence.extend(refs)
    y = np.asarray([v for wave in labels[1:] for v in wave], dtype=np.float64)
    models=plan["model_features"]
    train={name:[row for wave in matrices[:-1] for row in wave[name]]
        for name in models if name!="persistence"}
    last=matrices[-1]
    binding = {"fold": fold, "panel_hash": saved["panel_hash"],
        "origin_wave_hash": waves[-1]["wave_hash"], "outcome_history_cutoff": cutoff,
        "outcome_history_prefix_hash": ctx["prefix_content_hash"], "history_outcome_evidence_hash": _digest(evidence),
        "label_hash": _digest(y.tolist()), "training_row_count": len(y),
        "aligned_source_result_hash":None if aligned is None else aligned["result_hash"],
        "r5_evidence":r5_evidence,
        "training_feature_hashes": {name: _digest(matrix) for name,matrix in train.items()},
        "forecast_feature_hashes": {name: _digest(matrix) for name,matrix in last.items()}}
    return binding, train, last, y, ctx


def _missing(matrix):
    return any(value is None for row in matrix for value in row)


def _fit(train, last, y, source, name):
    low, high = source["minimum"], source["maximum"]
    if name == "persistence":
        raw, clipped, count = _predictions(np.asarray(last[name], dtype=np.float64)[:,0], low, high)
        return {"status": "OK", "reason": None, "algorithm": "last_observed_behavior",
            "coefficients": None, "rank": None, "singular_values": None, "condition_number": None,
            "raw_predictions": raw, "clipped_predictions": clipped, "clipping_count": count}
    coefficients = rank = singular = condition = None
    if _missing(train[name]) or _missing(last[name]):
        reason = "missing_required_feature"
    else:
        x = np.asarray(train[name], dtype=np.float64)
        coef, residual, rank, singular = np.linalg.lstsq(x, y, rcond=None)
        if not all(np.isfinite(a).all() for a in (coef, residual, singular)):
            raise ValueError("nonfinite least squares diagnostics")
        coefficients, rank, singular = coef.tolist(), int(rank), singular.tolist()
        condition = _condition_number(singular)
        reason = ("insufficient_training_rows" if x.shape[0] <= x.shape[1] else
                  "rank_deficient_training_design" if rank != x.shape[1] else None)
    raw = clipped = count = None
    if reason is None:
        raw, clipped, count = _predictions(np.asarray(last[name], dtype=np.float64) @ np.asarray(coefficients), low, high)
    return {"status": "OK" if reason is None else "NOT_ESTIMABLE", "reason": reason,
        "algorithm": "numpy.linalg.lstsq", "coefficients": coefficients, "rank": rank,
        "singular_values": singular, "condition_number": condition, "raw_predictions": raw,
        "clipped_predictions": clipped, "clipping_count": count}


def _candidate_reason(train,last):
    if _missing(train) or _missing(last):
        return "missing_required_feature"
    if len(train)<=len(train[0]):
        return "insufficient_training_rows"
    return None


def _fit_regularized(train,last,y,source,spec):
    """Use upstream estimators; save only a raw-coordinate affine predictor."""
    reason=_candidate_reason(train,last)
    coefficients=None
    raw=clipped=count=None
    if reason is None:
        from sklearn.exceptions import ConvergenceWarning
        from sklearn.linear_model import Ridge,Lasso,ElasticNet
        from sklearn.preprocessing import StandardScaler
        classes={"sklearn.linear_model.Ridge":Ridge,"sklearn.linear_model.Lasso":Lasso,
            "sklearn.linear_model.ElasticNet":ElasticNet}
        x=np.asarray(train,dtype=np.float64)[:,1:]
        scaler=StandardScaler()
        scaled=scaler.fit_transform(x)
        estimator=classes[spec["algorithm"]](**spec["parameters"])
        # Nonconvergence is an explicit error, never an accepted estimate.
        with warnings.catch_warnings():
            warnings.simplefilter("error",ConvergenceWarning)
            estimator.fit(scaled,y)
        slopes=np.asarray(estimator.coef_,dtype=np.float64)/scaler.scale_
        intercept=float(estimator.intercept_-scaler.mean_@slopes)
        coefficients=[intercept,*slopes.tolist()]
        if not np.isfinite(coefficients).all():
            raise ValueError("nonfinite regularized coefficients")
        raw,clipped,count=_predictions(np.asarray(last,dtype=np.float64)@np.asarray(coefficients),
            source["minimum"],source["maximum"])
    return {"status":"OK" if reason is None else "NOT_ESTIMABLE","reason":reason,
        "algorithm":spec["algorithm"],"coefficients":coefficients,
        "rank":None,"singular_values":None,"condition_number":None,
        "raw_predictions":raw,"clipped_predictions":clipped,"clipping_count":count}


def _tree_candidate(spec):
    return spec["preprocessing"]=="RAW_NONINTERCEPT_FLOAT32_TREE_INPUT"


def _fit_candidate(train,last,y,source,spec):
    if _tree_candidate(spec):
        return trees._fit(train,last,y,source,spec,_candidate_reason(train,last))
    return _fit_regularized(train,last,y,source,spec)


def issue_semantic_forecast(dataset, store, panel_plan, panel, outcomes, plan, *, fold_id,
        r5_path=None,r5_cursors=None,r5_consumer=None):
    """Fit a frozen historical origin via stopped replay or a bound live consumer."""
    binding, train, last, y, _ = _history(dataset, store, panel_plan, panel, outcomes, plan,
        fold_id, len(outcomes.records),r5_path=r5_path,r5_cursors=r5_cursors,
        r5_consumer=r5_consumer)
    origin = panel["waves"][-1]
    if len(dataset.records) != origin["journal_cutoff"] or len(store.records) != origin["observation_cutoff"]:
        raise ValueError("issue from the exact feature journal and sidecar origin prefixes")
    result = {"schema": FORECAST, "profile": "SYNTHETIC_RESEARCH_ONLY",
        "plan_hash": plan["plan_hash"], "actors": plan["actors"], "input": binding,
        "models": {name: (_fit_candidate(train[name],last[name],y,plan["outcome_source"],
            plan["candidate_models"][name]) if name in plan["candidate_models"] else
            _fit(train,last,y,plan["outcome_source"],name)) for name in plan["model_features"]},
        "runtime": _forecast_runtime(plan), "external_issuance_attested": False,
        "qualification_status": "NOT_ESTABLISHED"}
    result["forecast_hash"] = _digest(result)
    return result


def _validate_models(models, train, last, y, source, model_features,candidates):
    """Check saved predictions against their declared coefficients; never refit."""
    if type(models) is not dict or set(models) != set(model_features):
        raise ValueError("exact frozen forecast model set required")
    low, high = source["minimum"], source["maximum"]
    for name, model in models.items():
        fields="status reason algorithm coefficients rank singular_values condition_number raw_predictions clipped_predictions clipping_count"
        if name in candidates and _tree_candidate(candidates[name]):
            fields+=" tree_ensemble"
        _fields(model,fields,"model")
        if name == "persistence":
            if (model["algorithm"] != "last_observed_behavior" or model["reason"] is not None or
                    any(model[f] is not None for f in ("coefficients","rank","singular_values","condition_number"))):
                raise ValueError("invalid persistence diagnostics")
            reason = None
            expected = _predictions(np.asarray(last[name],dtype=np.float64)[:,0],low,high)
        elif name in candidates and _tree_candidate(candidates[name]):
            spec=candidates[name]
            if model["algorithm"]!=spec["algorithm"] or any(model[f] is not None for f in
                    ("coefficients","rank","singular_values","condition_number")):
                raise ValueError("invalid saved nonlinear algorithm or diagnostics")
            reason=_candidate_reason(train[name],last[name])
            artifact=model["tree_ensemble"]
            if reason is not None:
                if artifact is not None:
                    raise ValueError("unavailable nonlinear model cannot have fitted trees")
                expected=(None,None,None)
            else:
                expected=trees._predict(artifact,last[name],spec,source,y)
        elif name in candidates:
            if model["algorithm"]!=candidates[name]["algorithm"] or any(
                    model[f] is not None for f in ("rank","singular_values","condition_number")):
                raise ValueError("invalid saved regularized algorithm or diagnostics")
            reason=_candidate_reason(train[name],last[name])
            coef=model["coefficients"]
            if reason is not None:
                if coef is not None:
                    raise ValueError("unavailable regularized model cannot have fitted coefficients")
                expected=(None,None,None)
            else:
                if (type(coef) is not list or len(coef)!=len(model_features[name]) or
                        any(type(v) not in (int,float) or not isfinite(v) for v in coef)):
                    raise ValueError("invalid saved regularized coefficients")
                expected=_predictions(np.asarray(last[name],dtype=np.float64)@np.asarray(coef),low,high)
        else:
            if model["algorithm"] != "numpy.linalg.lstsq":
                raise ValueError("unexpected forecast algorithm")
            p = len(model_features[name])
            if _missing(train[name]) or _missing(last[name]):
                if any(model[f] is not None for f in ("coefficients","rank","singular_values","condition_number")):
                    raise ValueError("missing features cannot have fitted diagnostics")
                reason = "missing_required_feature"
            else:
                coef, rank, singular = model["coefficients"], model["rank"], model["singular_values"]
                if (type(coef) is not list or len(coef) != p or type(rank) is not int or
                        not 0 <= rank <= min(len(y),p) or type(singular) is not list or len(singular) != min(len(y),p) or
                        any(type(v) not in (int,float) or not isfinite(v) for v in coef+singular) or
                        any(v < 0 for v in singular) or model["condition_number"] != _condition_number(singular)):
                    raise ValueError("invalid saved least squares diagnostics")
                reason = ("insufficient_training_rows" if len(y) <= p else
                    "rank_deficient_training_design" if rank != p else None)
            expected = (None,None,None) if reason else _predictions(
                np.asarray(last[name],dtype=np.float64) @ np.asarray(model["coefficients"],dtype=np.float64),low,high)
        if model["status"] != ("OK" if reason is None else "NOT_ESTIMABLE") or model["reason"] != reason:
            raise ValueError("saved forecast status is inconsistent")
        if (model["raw_predictions"], model["clipped_predictions"], model["clipping_count"]) != expected:
            raise ValueError("saved predictions do not match frozen feature inputs and fitted numeric predictor")


def score_semantic_forecast(dataset, store, panel_plan, panel, outcomes, plan, forecast, *, target_cutoff,
        r5_path=None,r5_consumer=None):
    """Verify saved issuance inputs, then score an explicit later target version."""
    _check_hash(forecast, "forecast_hash")
    _fields(forecast, "schema profile plan_hash actors input models runtime external_issuance_attested qualification_status forecast_hash", "forecast")
    if (forecast["schema"] != FORECAST or forecast["profile"] != "SYNTHETIC_RESEARCH_ONLY" or
            forecast["plan_hash"] != plan["plan_hash"] or forecast["actors"] != plan["actors"] or
            forecast["runtime"] != _forecast_runtime(plan) or forecast["external_issuance_attested"] is not False or
            forecast["qualification_status"] != "NOT_ESTABLISHED"):
        raise ValueError("forecast profile, plan, roster or runtime mismatch")
    original = forecast["input"]
    r5_evidence=original["r5_evidence"]
    if plan["r5_feature"] is not None:
        _fields(r5_evidence,"binding_hash measure cursors issuance_head issuance_as_of selected_point_metadata_hash feature_series_hash",
            "saved R5 evidence")
    elif r5_evidence is not None:
        raise ValueError("unexpected R5 forecast evidence")
    k = original["outcome_history_cutoff"]
    binding, train, last, y, history_ctx = _history(dataset, store, panel_plan, panel, outcomes, plan,
        original["fold"]["fold_id"], k,r5_path=r5_path,
        r5_cursors=None if r5_evidence is None else r5_evidence["cursors"],
        r5_issuance=None if r5_evidence is None else r5_evidence["issuance_head"],r5_consumer=r5_consumer)
    if binding != original:
        raise ValueError("forecast input does not replay exactly")
    _validate_models(forecast["models"], train, last, y, plan["outcome_source"],plan["model_features"],
        plan["candidate_models"])
    fold = binding["fold"]
    if type(target_cutoff) is not int or target_cutoff <= k:
        raise ValueError("target outcome cutoff must be later than forecast history")
    ctx = _outcome_context(dataset, outcomes, plan["actors"], plan["outcome_source"], target_cutoff,
        fold["score_as_of"], panel["waves"][-1]["journal_cutoff"])
    spec = _behavior_spec(plan["actors"], plan["outcome_source"], target_cutoff, fold["target_at"])
    actual, evidence = _behavior_at(outcomes, spec, fold["target_at"], ctx, issuance=history_ctx)
    _target_ancestry_gate(outcomes, {"provenance":{"behavior_evidence":evidence}}, k, target_cutoff)
    # Also reject a later-appended target whose declared receipt timestamp
    # says that its fact already existed by the forecast origin.
    first_receipts = {}
    for record in ctx["receipt_records"]:
        key = (record["source"]["system"], record["fact_id"])
        first_receipts.setdefault(key, record["recorded_at"])
    origin_time = parse_time(fold["origin_as_of"], UTC)
    for item in evidence:
        record = item["record"]
        key = (record["source"]["system"], record["fact_id"])
        if parse_time(first_receipts[key], UTC) <= origin_time:
            raise ValueError("target fact receipt timestamp must follow the forecast origin")
    target = np.asarray([actual[a] for a in plan["actors"]], dtype=np.float64)
    scores = {}
    for name, model in forecast["models"].items():
        ok = model["status"] == "OK"
        scores[name] = {"status":model["status"], "reason":model["reason"],
            "n_evaluated":len(target) if ok else 0,
            "raw":_errors(model["raw_predictions"],target) if ok else None,
            "clipped":_errors(model["clipped_predictions"],target) if ok else None}
    result = {"schema":"sociolab.semantic-forecast-score.v5","profile":"SYNTHETIC_RESEARCH_ONLY",
        "plan_hash":plan["plan_hash"],"fold_id":fold["fold_id"],"forecast_hash":forecast["forecast_hash"],
        "target_cutoff":target_cutoff,"target_prefix_hash":ctx["prefix_content_hash"],
        "target_evidence_hash":_digest(evidence),"actor_count":len(target),"models":scores,
        "qualification_status":"NOT_ESTABLISHED","causal_effect_identified":False}
    result["score_hash"] = _digest(result)
    return result


def evaluate_semantic_forecasts(dataset, store, panel_plan, outcomes, plan, folds,*,r5_path=None,r5_consumer=None):
    """Require all planned folds; aggregate only complete model coverage."""
    _verify_plan(dataset, store, panel_plan, outcomes, plan)
    if type(folds) is not list or len(folds) != len(plan["folds"]):
        raise ValueError("all planned forecast folds required")
    scores = []
    previous_panel, previous_cutoff,previous_r5 = None, None,None
    for expected, item in zip(plan["folds"], folds):
        _fields(item, "panel forecast target_cutoff", "fold manifest")
        score = score_semantic_forecast(dataset, store, panel_plan, item["panel"], outcomes,
            plan, item["forecast"], target_cutoff=item["target_cutoff"],r5_path=r5_path,
            r5_consumer=r5_consumer)
        if score["fold_id"] != expected["fold_id"]:
            raise ValueError("fold manifest must follow frozen order")
        current_panel = item["panel"]
        cutoff = item["forecast"]["input"]["outcome_history_cutoff"]
        if previous_panel is not None:
            n = len(previous_panel["waves"])
            if (current_panel["waves"][:n] != previous_panel["waves"] or
                    current_panel["receipts"][:n] != previous_panel["receipts"]):
                raise ValueError("issued feature history changed between planned origins")
            if cutoff <= previous_cutoff:
                raise ValueError("outcome history prefixes must strictly increase across origins")
        current_r5=item["forecast"]["input"]["r5_evidence"]
        if previous_r5 is not None:
            pins=previous_r5["cursors"]
            if (current_r5["cursors"][:len(pins)]!=pins or
                    current_r5["issuance_head"]["sequence"]<previous_r5["issuance_head"]["sequence"]):
                raise ValueError("issued R5 cursor history changed between planned origins")
        previous_panel, previous_cutoff,previous_r5 = current_panel, cutoff,current_r5
        scores.append(score)
    total = len(plan["actors"])*len(scores)
    models = {}
    for name in plan["model_features"]:
        rows = [s["models"][name] for s in scores]
        covered = sum(r["n_evaluated"] for r in rows)
        metrics = None
        if covered == total:
            metrics = {variant:{
                "mae":fsum(r[variant]["mae"]*r["n_evaluated"] for r in rows)/total,
                "rmse":sqrt(fsum(r[variant]["rmse"]**2*r["n_evaluated"] for r in rows)/total)}
                for variant in ("raw","clipped")}
        models[name] = {"status":"OK" if metrics is not None else "NOT_ESTIMABLE",
            "n_evaluated":covered,"n_planned":total,"metrics":metrics,
            "unavailable_folds":[s["fold_id"] for s,r in zip(scores,rows) if r["status"]!="OK"]}
    comparisons = {}
    pairs=[("language_ols","own_lag_ols"),("language_network_ols","own_lag_ols"),
        ("language_network_ols","language_ols")]
    if plan["source_feature"] is not None:
        pairs.extend((("source_ols","own_lag_ols"),
            ("language_network_source_ols","language_network_ols"),
            ("language_network_source_ols","source_ols")))
    if plan["r5_feature"] is not None:
        pairs.extend((("r5_ols","own_lag_ols"),("language_network_r5_ols","language_network_ols"),
            ("language_network_r5_ols","r5_ols")))
        if plan["source_feature"] is not None:
            pairs.extend((("language_network_source_r5_ols","language_network_source_ols"),
                ("language_network_source_r5_ols","language_network_r5_ols")))
    pairs.extend((name,spec["baseline"]) for name,spec in plan["candidate_models"].items())
    for name,base in pairs:
        a,b = models[name]["metrics"],models[base]["metrics"]
        comparisons[name+"_minus_"+base] = None if a is None or b is None else a["clipped"]["mae"]-b["clipped"]["mae"]
    result = {"schema":"sociolab.semantic-forecast-evaluation.v5","profile":"SYNTHETIC_RESEARCH_ONLY",
        "plan_hash":plan["plan_hash"],"fold_count":len(scores),"actor_forecast_count":total,
        "scores":scores,"models":models,"clipped_pooled_mae_differences":comparisons,
        "qualification_status":"NOT_ESTABLISHED","external_issuance_attested":False,
        "empirical_accuracy_established":False,"causal_effect_identified":False}
    result["result_hash"] = _digest(result)
    return result

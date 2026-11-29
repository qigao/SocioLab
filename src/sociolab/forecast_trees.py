"""Bounded non-executable tree predictor artifacts for the frozen forecast.

Train only with upstream scikit-learn. The numeric representation is a
prediction contract, not a serialized estimator or an alternate trainer.
"""
from math import isfinite

import numpy as np

from .behavior_forecast import _predictions


TREE_MODELS={
    "gradient_boosting":{"algorithm":"sklearn.ensemble.GradientBoostingRegressor",
        "parameters":{"loss":"squared_error","n_estimators":32,"learning_rate":0.1,
            "max_depth":3,"min_samples_leaf":2,"subsample":1.0,"random_state":0,
            "init":None},
        "preprocessing":"RAW_NONINTERCEPT_FLOAT32_TREE_INPUT"},
    "random_forest":{"algorithm":"sklearn.ensemble.RandomForestRegressor",
        "parameters":{"criterion":"squared_error","n_estimators":32,"max_depth":3,
            "min_samples_leaf":2,"max_features":1.0,"bootstrap":True,
            "random_state":0,"n_jobs":1},
        "preprocessing":"RAW_NONINTERCEPT_FLOAT32_TREE_INPUT"},
}
SCHEMA="sociolab.numeric-tree-ensemble.v1"


def _number(value):
    return type(value) in (int,float) and isfinite(value)


def _export_tree(estimator):
    tree=estimator.tree_
    return [[None,None,None,None,float(tree.value[i,0,0])]
        if tree.children_left[i]==-1 else
        [int(tree.children_left[i]),int(tree.children_right[i]),
            int(tree.feature[i]),float(tree.threshold[i]),None]
        for i in range(tree.node_count)]


def _validate_tree(nodes,nfeatures,max_depth):
    if type(nodes) is not list or not 1<=len(nodes)<=(1<<(max_depth+1))-1:
        raise ValueError("numeric tree node budget exceeded")
    pending=[(0,0)]
    seen=set()
    while pending:
        i,depth=pending.pop()
        if i in seen or depth>max_depth:
            raise ValueError("invalid numeric tree topology or depth")
        seen.add(i)
        row=nodes[i]
        if type(row) is not list or len(row)!=5:
            raise ValueError("invalid numeric tree node")
        left,right,feature,threshold,value=row
        if left is None:
            if any(v is not None for v in (right,feature,threshold)) or not _number(value):
                raise ValueError("invalid numeric tree leaf")
        else:
            if (type(left) is not int or type(right) is not int or left==right or
                    not i<left<len(nodes) or not i<right<len(nodes) or
                    type(feature) is not int or not 0<=feature<nfeatures or
                    not _number(threshold) or value is not None):
                raise ValueError("invalid numeric tree split")
            pending.extend(((right,depth+1),(left,depth+1)))
    if len(seen)!=len(nodes):
        raise ValueError("unreachable numeric tree nodes")


def _leaf_value(nodes,row):
    i=0
    while nodes[i][0] is not None:
        left,right,feature,threshold,_=nodes[i]
        i=left if float(row[feature])<=threshold else right
    return nodes[i][4]


def _predict(artifact,last,spec,source,y):
    """Validate finite, bounded numeric trees, then apply the frozen policy."""
    if (type(artifact) is not dict or set(artifact)!={"schema","initial","trees"} or
            artifact["schema"]!=SCHEMA or not _number(artifact["initial"])):
        raise ValueError("invalid numeric tree ensemble")
    parameters=spec["parameters"]
    trees=artifact["trees"]
    if type(trees) is not list or len(trees)!=parameters["n_estimators"]:
        raise ValueError("numeric tree ensemble size differs from frozen policy")
    x=np.asarray(last,dtype=np.float32)[:,1:]
    if not np.isfinite(x).all():
        raise ValueError("nonfinite tree prediction input")
    boosting=spec["algorithm"]=="sklearn.ensemble.GradientBoostingRegressor"
    expected_initial=float(np.mean(y)) if boosting else 0.0
    if not np.isclose(artifact["initial"],expected_initial,rtol=1e-12,atol=1e-12):
        raise ValueError("numeric tree initial prediction differs from training policy")
    raw=np.full(len(x),artifact["initial"],dtype=np.float64)
    for nodes in trees:
        _validate_tree(nodes,x.shape[1],parameters["max_depth"])
        predicted=np.asarray([_leaf_value(nodes,row) for row in x],dtype=np.float64)
        if boosting:
            raw+=parameters["learning_rate"]*predicted
        else:
            raw+=predicted
    if not boosting:
        raw/=len(trees)
    return _predictions(raw,source["minimum"],source["maximum"])


def _fit(train,last,y,source,spec,reason):
    artifact=None
    raw=clipped=count=None
    if reason is None:
        from sklearn.ensemble import GradientBoostingRegressor,RandomForestRegressor
        classes={"sklearn.ensemble.GradientBoostingRegressor":GradientBoostingRegressor,
            "sklearn.ensemble.RandomForestRegressor":RandomForestRegressor}
        estimator=classes[spec["algorithm"]](**spec["parameters"])
        estimator.fit(np.asarray(train,dtype=np.float64)[:,1:],y)
        boosting=spec["algorithm"]=="sklearn.ensemble.GradientBoostingRegressor"
        trees=estimator.estimators_[:,0] if boosting else estimator.estimators_
        artifact={"schema":SCHEMA,"initial":float(estimator.init_.constant_[0,0]) if boosting else 0.0,
            "trees":[_export_tree(tree) for tree in trees]}
        raw,clipped,count=_predict(artifact,last,spec,source,y)
    return {"status":"OK" if reason is None else "NOT_ESTIMABLE","reason":reason,
        "algorithm":spec["algorithm"],"coefficients":None,"rank":None,
        "singular_values":None,"condition_number":None,"tree_ensemble":artifact,
        "raw_predictions":raw,"clipped_predictions":clipped,"clipping_count":count}

"""Forward quoting under the fixed information-availability protocol.

Inputs are the validated panel and P-M predictions. No fitting, cleaning, file
access, or current target NDQ quote enters these rules. History metadata refers
to NDQ; hedge availability is checked separately in the common panel.
"""
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from statistics import median

from src.spread import make_quotes
from src.spread.directional import round_endpoints

D = Decimal
ZERO, TWO = D(0), D(2)
BAR = timedelta(seconds=5)
FAMILIES = ('Q0', 'Q1', 'QD', 'QE_MARGINAL', 'QE_HEDGE_ONLY', 'QM_ROLL', 'QM_LAG')


def _number(value):
    number = value if isinstance(value, D) else D(str(value))
    if not number.is_finite():
        raise ValueError('Nonfinite quote input')
    return number


def _utc(text):
    if not isinstance(text, str):
        raise ValueError('Timestamp must be an explicit UTC string')
    result = datetime.fromisoformat(text.replace('Z', '+00:00'))
    if result.tzinfo is None or result.utcoffset() != timedelta(0):
        raise ValueError('Timestamp must be explicit UTC')
    return result


def _text(stamp):
    return stamp.isoformat().replace('+00:00', 'Z') if stamp is not None else ''


def _market_quote(row, prefix):
    """Only call on a historical row already admitted by time availability."""
    bid, ask = (_number(row[f'{prefix}_{side}_aud']) for side in ('bid', 'ask'))
    if not ZERO < bid <= ask:
        raise ValueError('Invalid historical market quote; cannot silently clean it')
    return bid, ask


def _history(by_label, decision, count, *, boundary=False):
    """Return an exact continuous window, or None; never skip a missing bar."""
    delay = 1 if boundary else 2
    last = decision-delay*BAR
    labels = [last-(count-1-j)*BAR for j in range(count)]
    result = []
    for label in labels:
        row = by_label.get(label)
        if row is None:
            return None
        available = _utc(row['target_available_utc'])
        legal = available <= decision if boundary else available < decision
        if not legal:
            raise ValueError('Historical NDQ availability violates its rule')
        result.append(row)
    return result


def _feature(history):
    if not history:
        return None, None
    return _utc(history[-1]['target_label_utc']), max(_utc(r['target_available_utc']) for r in history)


def _pm_feature(prediction, decision):
    if prediction['fallback']:
        return None, None
    # These defaults are the protocol's mandatory PM_ROLL end of window.
    # The pricing producer may provide the same fields explicitly for auditing.
    label = _utc(prediction.get('feature_last_label_utc') or _text(decision-2*BAR))
    available = _utc(prediction.get('feature_max_available_utc') or _text(label+BAR))
    if label != decision-2*BAR or available != label+BAR or available >= decision:
        raise ValueError('PM_ROLL feature boundary is inconsistent with the fixed forward protocol')
    return label, available


def _combine_features(*features):
    labels = [f[0] for f in features if f[0] is not None]
    available = [f[1] for f in features if f[1] is not None]
    return max(labels) if labels else None, max(available) if available else None


def _output(label, model, venue, bid, ask, tick, center_fallback, width_fallback, feature):
    bid_tick, ask_tick = round_endpoints(bid, ask, tick, make_quotes)
    return {
        'target_label_utc': label, 'model': model, 'venue': venue,
        'bid_raw_aud': bid, 'ask_raw_aud': ask,
        'center_raw_aud': (bid+ask)/TWO, 'spread_raw_aud': ask-bid,
        'bid_tick_aud': bid_tick, 'ask_tick_aud': ask_tick,
        'center_tick_aud': (bid_tick+ask_tick)/TWO, 'spread_tick_aud': ask_tick-bid_tick,
        'center_fallback': center_fallback, 'width_fallback': width_fallback,
        'feature_last_label_utc': _text(feature[0]),
        'feature_max_available_utc': _text(feature[1]),
    }


def build_quotes(panel, pricing_predictions):
    """Return 20 long quote records per target row without changing inputs.

    14 BOTH records: seven width/cost families × P2/PM_ROLL base centers.
    2 BOTH records: ASX quote strict/boundary persistence.
    4 venue-specific records: OWN strict/boundary persistence, NDQ.AX/NDQ.CHA.

    Production caller passes 4320 rows. Smaller/gapped panels are supported
    for validation of cold starts and missing-window handling; caller retains
    responsibility for the unchanged production target sample.
    """
    if not panel:
        raise ValueError('A nonempty sorted panel is required')
    labels = [_utc(r['target_label_utc']) for r in panel]
    if labels != sorted(labels) or len(labels) != len(set(labels)):
        raise ValueError('Panel labels must be sorted and unique')
    for row, label in zip(panel, labels):
        if _utc(row['decision_utc']) != label or _utc(row['target_available_utc']) != label+BAR:
            raise ValueError('Panel does not implement the fixed forward clock')
    by_label = dict(zip(labels, panel))
    pm = {}
    for prediction in pricing_predictions:
        if prediction['model'] != 'PM_ROLL':
            continue
        if prediction['venue'] != 'BOTH':
            raise ValueError('PM_ROLL must use the common ASX-derived center')
        label = _utc(prediction['target_label_utc'])
        if label in pm:
            raise ValueError('Duplicate PM_ROLL target')
        if type(prediction['fallback']) is not bool:
            raise ValueError('PM_ROLL fallback must be an explicit bool')
        pm[label] = prediction
    if set(pm) != set(labels):
        raise ValueError('PM_ROLL and quoting target keys differ')

    output = []
    # More than needed to preserve the accepted finite Decimal input digits.
    # All candidate calculations are additions/products; no fitted ratios.
    with localcontext() as ctx:
        ctx.prec = 300
        for row, decision in zip(panel, labels):
            label = row['target_label_utc']
            v, lo, hi, q0, q1, c, marginal, tick = (
                _number(row[name]) for name in ('p2_known_aud', 'L_known_aud', 'U_known_aud',
                'q0_half_aud', 'q1_half_aud', 'nonhedge_rate', 'marginal_rate', 'tick_aud'))
            if not ZERO < lo <= hi or v <= 0 or tick <= 0 or min(q0, q1, c, marginal) < 0:
                raise ValueError('Invalid known pricing/cost inputs')
            if marginal != D('.0002') or c < marginal:
                raise ValueError('The fixed cost specification requires margin+basis=.0002 and creation charges >=0')
            p = pm[decision]
            center_pm = _number(p['prediction_aud'])
            if p['fallback'] and center_pm != v:
                raise ValueError('PM_ROLL fallback must equal the known P2')
            feature_pm = _pm_feature(p, decision)
            roll_history = _history(by_label, decision, 60)
            lag_history = _history(by_label, decision, 1)
            if roll_history is None:
                roll_width, roll_fallback = TWO*q0, True
            else:
                widths = []
                for old in roll_history:
                    bid, ask = _market_quote(old, 'ax')
                    widths.append(ask-bid)
                roll_width, roll_fallback = median(widths), False
            if lag_history is None:
                lag_width, lag_fallback = TWO*q0, True
            else:
                bid, ask = _market_quote(lag_history[-1], 'ax')
                lag_width, lag_fallback = ask-bid, False

            for center_name, center, center_fallback, center_feature in (
                ('P2', v, False, (None, None)),
                ('PM_ROLL', center_pm, p['fallback'], feature_pm),
            ):
                for family in FAMILIES:
                    width_fallback, width_feature = False, (None, None)
                    if family in ('Q0', 'Q1'):
                        half = q0 if family == 'Q0' else q1
                        bid, ask = center-half, center+half
                    elif family in ('QD', 'QE_MARGINAL', 'QE_HEDGE_ONLY'):
                        rate = c if family == 'QD' else marginal if family == 'QE_MARGINAL' else ZERO
                        bid, ask = center+(lo-v)-v*rate, center+(hi-v)+v*rate
                    else:
                        width, width_fallback, history = ((roll_width, roll_fallback, roll_history)
                            if family == 'QM_ROLL' else (lag_width, lag_fallback, lag_history))
                        bid, ask = center-width/TWO, center+width/TWO
                        width_feature = _feature(history)
                    feature = _combine_features(center_feature, width_feature)
                    output.append(_output(label, f'{family}_{center_name}', 'BOTH', bid, ask, tick,
                                          center_fallback, width_fallback, feature))

            for boundary, suffix in ((False, 'STRICT'), (True, 'BOUNDARY')):
                history = _history(by_label, decision, 1, boundary=boundary)
                feature, fallback = _feature(history), history is None
                for model, venue, prefix in ((f'ASX_QUOTE_{suffix}', 'BOTH', 'ax'),
                                             (f'OWN_QUOTE_{suffix}', 'NDQ.AX', 'ax'),
                                             (f'OWN_QUOTE_{suffix}', 'NDQ.CHA', 'cha')):
                    bid, ask = (v-q0, v+q0) if fallback else _market_quote(history[-1], prefix)
                    output.append(_output(label, model, venue, bid, ask, tick, fallback, fallback, feature))
    return output

// This must return the name of the ADR algorithm.
export function name() {
    return "Force DR2";
}

// This must return the id of the ADR algorithm.
export function id() {
    return "force-dr2";
}

export function handle(req) {
    let resp = {
        dr: 2,
        txPowerIndex: req.maxTxPowerIndex,
        nbTrans: req.nbTrans
    }
    return resp;
}
// This must return the name of the ADR algorithm.
export function name() {
    return "Force NBTrans=3 DR=5 ADR";
}

// This must return the id of the ADR algorithm.
export function id() {
    return "force-nbtrans-3-dr-5";
}

export function handle(req) {
    let resp = {
        dr: 5,
        txPowerIndex: req.maxTxPowerIndex,
        nbTrans: 3
    }
    return resp;
}
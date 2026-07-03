"""
SmartScheduler - Fairness unificata (Caso A e Caso B)

Un solo modulo per tutta l'equità: max-min e leximin, per entrambi i casi.

Contenuto:
  - espressione_punteggio()  : traduce le preferenze di un lavoratore in una espressione lineare CP-SAT sulle variabili shift
  - max_min()                : ottimizzazione max-min 
  - leximin()                : ottimizzazione leximin (lessicografica dal basso), generica per Caso A e Caso B

Criterio di equità (criticità B1): non si massimizza la media (che può sacrificare un singolo), ma il minimo; il leximin poi sistema l'intera scala dal basso verso l'alto. 
Per il Caso B si usa un leximin unico su tutti i lavoratori (criticità A4): tratta standard e specializzati come popolazione unica, esponendo invece di nascondere l'eventuale asimmetria.

Normalizzazione (criticità B2): dentro il solver i punteggi grezzi restano liberi (interi); la comparabilità tra lavoratori con range diversi si ottiene
nel confronto del minimo via moltiplicazione incrociata (niente divisioni esatte, che sovravincolerebbero il modello).
"""

from ortools.sat.python import cp_model
from core import GIORNI, TURNI, MATTINA, POMERIGGIO, NOTTE, FESTIVI, build_core
import preferences as pref

SCALA = 1000


def _giorno_settimana(g):
    return g % 7


def espressione_punteggio(model, shift, lavoratore):
    """Espressione lineare CP-SAT del punteggio grezzo. Ritorna (expr, min_t, max_t)."""
    w = lavoratore.id
    termini = []
    for p in lavoratore.preferenze:
        if p.tipo == pref.PREF_TURNO:
            for g in range(GIORNI):
                termini.append(p.intensita * p.direzione * shift[(w, g, p.turno)])
        elif p.tipo == pref.PREF_FESTIVO:
            for g in FESTIVI:
                for t in TURNI:
                    termini.append(p.intensita * p.direzione * shift[(w, g, t)])
        elif p.tipo == pref.PREF_GIORNO_OFF:
            giorni_target = [g for g in range(GIORNI)
                             if _giorno_settimana(g) == p.giorno_settimana]
            for g in giorni_target:
                for t in TURNI:
                    termini.append(-p.intensita * shift[(w, g, t)])
        elif p.tipo == pref.PREF_DISPONIBILITA:
            g = p.giorno
            for t in TURNI:
                termini.append(p.intensita * p.direzione * shift[(w, g, t)])
    expr = sum(termini) if termini else 0
    min_t, max_t = pref.range_teorico(lavoratore)
    return expr, int(min_t), int(max_t)


def _setup_grezzi(model, shift, lavoratori):
    grezzi, ranges = {}, {}
    for lav in lavoratori:
        expr, min_t, max_t = espressione_punteggio(model, shift, lav)
        if max_t == min_t:
            ranges[lav.id] = None
            continue
        g = model.new_int_var(min_t, max_t, f"grezzo_{lav.id}")
        model.add(g == expr)
        grezzi[lav.id] = g
        ranges[lav.id] = (min_t, max_t)
    return grezzi, ranges


def _estrai_assign(solver, shift, info):
    assign = {}
    for w in info["workers"]:
        for g in range(GIORNI):
            a = None
            for t in TURNI:
                if solver.value(shift[(w, g, t)]) == 1:
                    a = t
            assign[(w, g)] = a
    return assign


def max_min(lavoratori, caso="A", n_standard=13, n_specializzati=7, time_limit=60):
    """Massimizza il minimo. Ritorna (status, assign, sodd_finali, minimo)."""
    model, shift, info = build_core(
        caso=caso, n_standard=n_standard, n_specializzati=n_specializzati
    )
    grezzi, ranges = _setup_grezzi(model, shift, lavoratori)
    min_norm = model.new_int_var(0, SCALA, "min_norm")
    for lav in lavoratori:
        r = ranges.get(lav.id)
        if r is None:
            continue
        min_t, max_t = r
        model.add(min_norm * (max_t - min_t) <= (grezzi[lav.id] - min_t) * SCALA)
    model.maximize(min_norm)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_search_workers = 8
    status = solver.solve(model)
    nome = {cp_model.OPTIMAL: "OPTIMAL", cp_model.FEASIBLE: "FEASIBLE",
            cp_model.INFEASIBLE: "INFEASIBLE"}.get(status, "ALTRO")
    assign, sodd_finali, minimo = {}, {}, None
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        assign = _estrai_assign(solver, shift, info)
        for lav in lavoratori:
            aw = {g: assign.get((lav.id, g)) for g in range(GIORNI)}
            sodd_finali[lav.id] = pref.soddisfazione_normalizzata(lav, aw)
        minimo = solver.value(min_norm) / SCALA
    return nome, assign, sodd_finali, minimo


def leximin(lavoratori, caso="A", n_standard=13, n_specializzati=7,
            time_limit=60, verbose=True):
    """Leximin lessicografico dal basso. Generico Caso A/B.
    Ritorna (assign, sodd_finali, livelli, info)."""
    con_pref = [l for l in lavoratori if pref.range_teorico(l)[0] != pref.range_teorico(l)[1]]
    da_congelare = set(l.id for l in con_pref)
    vincoli_congelati = []
    livelli = []
    ultimo_assign, ultima_info = {}, None
    round_n = 0
    while da_congelare:
        round_n += 1
        model, shift, info = build_core(
            caso=caso, n_standard=n_standard, n_specializzati=n_specializzati
        )
        ultima_info = info
        grezzi, ranges = _setup_grezzi(model, shift, lavoratori)
        for lav_id, soglia in vincoli_congelati:
            min_t, max_t = ranges[lav_id]
            model.add((grezzi[lav_id] - min_t) * SCALA >= soglia * (max_t - min_t))
        min_norm = model.new_int_var(0, SCALA, f"min_norm_r{round_n}")
        for lav in con_pref:
            if lav.id not in da_congelare:
                continue
            min_t, max_t = ranges[lav.id]
            model.add(min_norm * (max_t - min_t) <= (grezzi[lav.id] - min_t) * SCALA)
        model.maximize(min_norm)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = time_limit
        solver.parameters.num_search_workers = 8
        status = solver.solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            if verbose:
                print(f"  round {round_n}: non risolto, stop")
            break
        livello = solver.value(min_norm)
        livelli.append(livello / SCALA)
        congelati_ora = []
        for lav in con_pref:
            if lav.id not in da_congelare:
                continue
            min_t, max_t = ranges[lav.id]
            gval = solver.value(grezzi[lav.id])
            norm_int = round((gval - min_t) * SCALA / (max_t - min_t))
            if norm_int <= livello + 1:
                congelati_ora.append((lav.id, livello))
        if not congelati_ora:
            piu_basso = min(
                ((lav.id, round((solver.value(grezzi[lav.id]) - ranges[lav.id][0])
                                * SCALA / (ranges[lav.id][1] - ranges[lav.id][0])))
                 for lav in con_pref if lav.id in da_congelare),
                key=lambda x: x[1],
            )
            congelati_ora = [(piu_basso[0], livello)]
        for lav_id, soglia in congelati_ora:
            vincoli_congelati.append((lav_id, soglia))
            da_congelare.discard(lav_id)
        if verbose:
            nomi = [l.nome for l in con_pref if l.id in [c[0] for c in congelati_ora]]
            print(f"  round {round_n}: livello garantito = {livello/SCALA:.3f}, "
                  f"congelati: {nomi}")
        ultimo_assign = _estrai_assign(solver, shift, info)
    sodd_finali = {}
    for lav in lavoratori:
        aw = {g: ultimo_assign.get((lav.id, g)) for g in range(GIORNI)}
        sodd_finali[lav.id] = pref.soddisfazione_normalizzata(lav, aw)
    return ultimo_assign, sodd_finali, livelli, ultima_info


def lavoratori_caso_A():
    """13 lavoratori omogenei; i primi 4 con preferenze."""
    L = pref.lavoratori_esempio()
    for i in range(4, 13):
        L.append(pref.Lavoratore(i, f"W{i}", []))
    return L


def lavoratori_caso_B():
    """20 lavoratori: 0..12 standard, 13..19 specializzati; alcuni con preferenze."""
    L = []
    L.append(pref.Lavoratore(0, "Std-A", [
        pref.Preferenza(pref.PREF_TURNO, 3, pref.DESIDERA, turno=MATTINA),
        pref.Preferenza(pref.PREF_TURNO, 2, pref.EVITA, turno=NOTTE),
    ]))
    L.append(pref.Lavoratore(1, "Std-B", [
        pref.Preferenza(pref.PREF_FESTIVO, 5, pref.EVITA),
    ]))
    L.append(pref.Lavoratore(2, "Std-C", []))
    L.append(pref.Lavoratore(3, "Std-D", [
        pref.Preferenza(pref.PREF_TURNO, 4, pref.DESIDERA, turno=POMERIGGIO),
        pref.Preferenza(pref.PREF_FESTIVO, 3, pref.EVITA),
    ]))
    for i in range(4, 13):
        L.append(pref.Lavoratore(i, f"Std{i}", []))
    L.append(pref.Lavoratore(13, "Spec-E", [
        pref.Preferenza(pref.PREF_TURNO, 4, pref.EVITA, turno=NOTTE),
    ]))
    L.append(pref.Lavoratore(14, "Spec-F", [
        pref.Preferenza(pref.PREF_FESTIVO, 5, pref.EVITA),
        pref.Preferenza(pref.PREF_TURNO, 3, pref.DESIDERA, turno=MATTINA),
    ]))
    for i in range(15, 20):
        L.append(pref.Lavoratore(i, f"Spec{i}", []))
    return L


if __name__ == "__main__":
    print("=" * 64)
    print("CASO A - leximin")
    print("=" * 64)
    LA = lavoratori_caso_A()
    _, soddA, livA, _ = leximin(LA, caso="A", time_limit=60)
    for lav in LA[:4]:
        print(f"  {lav.nome}: {soddA[lav.id]:.3f}")
    print(f"  livelli: {[round(x,3) for x in livA]}")

    print("\n" + "=" * 64)
    print("CASO B - leximin unico (13 std + 7 spec)")
    print("=" * 64)
    LB = lavoratori_caso_B()
    _, soddB, livB, _ = leximin(LB, caso="B", time_limit=90)
    std = [soddB[l.id] for l in LB if l.id < 13 and pref.range_teorico(l)[0] != pref.range_teorico(l)[1]]
    spec = [soddB[l.id] for l in LB if l.id >= 13 and pref.range_teorico(l)[0] != pref.range_teorico(l)[1]]
    print(f"  media standard con pref:      {sum(std)/len(std):.3f}")
    print(f"  media specializzati con pref: {sum(spec)/len(spec):.3f}")
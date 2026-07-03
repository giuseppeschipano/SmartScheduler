"""
Core unico del modello CP-SAT

Questo è il modello del progetto: un solo posto in cui vivono tutti i vincoli hard della traccia. Ogni criticita' (A2, A3, A4, ...) si appoggia a questo core
invece di re-implementare i vincoli.

Nessun LLM qui dentro: è puro livello simbolico.

Vincoli hard implementati                                                 (categorie della traccia tra parentesi):
  H1  copertura minima per turno                                          (minimum staffing levels)
  H2  al più un turno al giorno                                           (legal requirements)
  H3  no turni consecutivi                                                (mandatory rest periods)
  H4  due giorni liberi dopo la notte                                     (mandatory rest periods)
  H5  max 36 ore a settimana                                              (maximum working hours)
  H6  conteggio 25 turni/mese                                             (legal requirements)
  H7  almeno un giorno di riposo a sett.                                  (mandatory rest periods) 
  A3  stato pregresso (riguarda ciò che succede prima del 7 dicembre)     (legal requirements al contorno)

Casi d'uso:
  Caso A: 13 lavoratori omogenei, >=2 per turno.
  Caso B: 13 standard + 7 specializzati; >=2 standard e >=1 specializzato per turno; uno specializzato puè coprire uno slot standard.

Convenzioni:
  shift[w,g,t] = 1 se il lavoratore w lavora il giorno g nel turno t
  t: 0=mattina(8-14,6h), 1=pomeriggio(14-20,6h), 2=notte(20-8,12h, "doppio")
  g=0 = lunedi' 7 dic 2026; 31 giorni; la notte conta 2 nelle ore e nei 25.
  La notte è ancorata al giorno di inizio g; i 2 liberi sono g+1 e g+2.
"""

from ortools.sat.python import cp_model

# COSTANTI DEL DOMINIO
GIORNI = 31
MATTINA, POMERIGGIO, NOTTE = 0, 1, 2
TURNI = [MATTINA, POMERIGGIO, NOTTE]
NOMI_TURNO = {MATTINA: "Mattina", POMERIGGIO: "Pomeriggio", NOTTE: "Notte"}

ORE = {MATTINA: 6, POMERIGGIO: 6, NOTTE: 12}        # durata
CARICO_25 = {MATTINA: 1, POMERIGGIO: 1, NOTTE: 2}   # peso nel conteggio dei 25

MAX_ORE_SETTIMANA = 36
TURNI_RICHIESTI = 25

# Festivi nell'orizzonte (g=0 -> 7 dic). Usati nella fairness (B3).
# 8 dic=g1, 25 dic=g18, 26 dic=g19, 1 gen=g25, 6 gen=g30.
FESTIVI = [1, 18, 19, 25, 30]

# Settimane come blocchi di 7 giorni: [0..6][7..13][14..20][21..27][28..30]
SETTIMANE = [range(i, min(i + 7, GIORNI)) for i in range(0, GIORNI, 7)]

# Tipi di lavoratore (Caso B)
STANDARD, SPECIALIZZATO = "standard", "specializzato"


# COSTRUZIONE DEL MODELLO
def build_core(
    caso="A",
    n_standard=13,
    n_specializzati=7,
    min_per_shift=2,           # Caso A: minimo per turno
    min_standard=2,            # Caso B: standard minimi per turno
    min_specializzati=1,       # Caso B: specializzati minimi per turno
    prior_history=None,        # A3: stato pregresso {(w, giorno_neg): turno}
):
    """
    Costruisce il modello CP-SAT con tutti i vincoli hard.

    Ritorna (model, shift, info) dove info contiene metadati utili (numero lavoratori, tipi, ecc.) per verificatore e fairness.

    prior_history: dizionario opzionale che descrive cosa hanno fatto i lavoratori nei giorni PRIMA del 7 dic. Chiavi (w, d) con d in {-1,-2}
                (d=-1 = 6 dic, d=-2 = 5 dic) e valore = turno svolto. Default: tutti riposati (assunzione dichiarata, criticità A3).
    """
    model = cp_model.CpModel()

    # definizione lavoratori e tipi 
    if caso == "A":
        n_workers = n_standard if n_standard else 13
        tipo = {w: STANDARD for w in range(n_workers)}  # omogenei
    else:  # Caso B
        n_workers = n_standard + n_specializzati
        tipo = {}
        for w in range(n_workers):
            tipo[w] = STANDARD if w < n_standard else SPECIALIZZATO #0-12 standard, 13-19 specializzati

    workers = list(range(n_workers))
    specializzati = [w for w in workers if tipo[w] == SPECIALIZZATO]
    standard = [w for w in workers if tipo[w] == STANDARD]

    # variabili 
    shift = {
        (w, g, t): model.new_bool_var(f"s_w{w}_g{g}_t{t}")
        for w in workers for g in range(GIORNI) for t in TURNI
    }

    # H1 - COPERTURA (minimum staffing levels)
    if caso == "A":
        # almeno min_per_shift lavoratori qualsiasi per turno
        for g in range(GIORNI):
            for t in TURNI:
                model.add(sum(shift[(w, g, t)] for w in workers) >= min_per_shift) #per ogni giorno, questa condizione deve essere >= 2 (2 lavoratori minimo al giorno)
    else:
        # Caso B: per ogni turno
        #   - almeno min_specializzati specializzati
        #   - almeno min_standard "ruoli standard", coperti da standard
        #     OPPURE da specializzati in eccedenza (uno spec puo' fare da std)
        for g in range(GIORNI):
            for t in TURNI:
                # vincolo specialisti: gli specializzati in servizio >= min_specializzati
                model.add(sum(shift[(w, g, t)] for w in specializzati) >= min_specializzati)
                # vincolo copertura totale: standard + specializzati >= min_standard + min_specializzati (cosi' i ruoli standard sono coperti da std o da spec in più)
                model.add(sum(shift[(w, g, t)] for w in workers) >= min_standard + min_specializzati)
                # i ruoli standard veri e propri: almeno min_standard tra (standard) + (specializzati eccedenti). Garantito dai due vincoli sopra: totale >= 3 e spec >= 1 => std-equivalenti >= 2.
                 

    # H2 - AL PIU' UN TURNO AL GIORNO (legal requirements)
    for w in workers:
        for g in range(GIORNI):
            model.add_at_most_one([shift[(w, g, t)] for t in TURNI])

    # ------------------------------------------------------------------------
    # H3 - NO TURNI CONSECUTIVI (mandatory rest periods)
    #   "Consecutivi" = turni FISICAMENTE a contatto nel tempo.
    #   L'unica coppia a contatto a cavallo di due giorni e' notte(g)->mattina(g+1): la notte termina alle 8 e la mattina inizia alle 8 (zero stacco).
    #   Non è invece consecutivo pomeriggio(g)->mattina(g+1): tra la fine del pomeriggio (20:00) e l'inizio della mattina (8:00) ci sono 12 ore di stacco (la notte la copre un altro lavoratore). Quindi NON va vietato.
    #   notte(g)->mattina(g+1) e' comunque già implicato da H4.
    
    for w in workers:
        for g in range(GIORNI - 1):
            model.add(shift[(w, g, NOTTE)] + shift[(w, g + 1, MATTINA)] <= 1)


    # H4 - DUE GIORNI LIBERI DOPO LA NOTTE (mandatory rest periods)
    for w in workers:
        for g in range(GIORNI):
            for delta in (1, 2):
                gg = g + delta
                if gg < GIORNI:
                    for t in TURNI:
                        model.add(shift[(w, gg, t)] == 0).only_enforce_if(shift[(w, g, NOTTE)])

    
    # H5 - MAX 36 ORE A SETTIMANA (maximum working hours)
    for w in workers:
        for s in SETTIMANE:
            model.add(sum(ORE[t] * shift[(w, g, t)] for g in s for t in TURNI)<= MAX_ORE_SETTIMANA)

    
    # H6 - CONTEGGIO 25 TURNI/MESE (legal requirements); notte conta 2
    for w in workers:
        model.add(sum(CARICO_25[t] * shift[(w, g, t)] for g in range(GIORNI) for t in TURNI)== TURNI_RICHIESTI)


    # H7 - ALMENO UN GIORNO DI RIPOSO A SETTIMANA (mandatory rest periods)
    #   Oni settimana (blocco di 7 gg, l'ultima parziale di 3) deve contenere almeno un giorno SENZA alcun turno per ciascun lavoratore.
    #   Equivale a: turni lavorati nella settimana <= (giorni della settimana - 1).
    # ------------------------------------------------------------------------
    for w in workers:
        for s in SETTIMANE:
            giorni_settimana = len(list(s))
            giorni_lavorati = sum(shift[(w, g, t)] for g in s for t in TURNI)
            # almeno 1 giorno libero -> al piu' (giorni-1) giorni con un turno
            model.add(giorni_lavorati <= giorni_settimana - 1)

   
    # A3 - STATO PREGRESSO. Gancio: di default tutti riposati.
    #   Se prior_history è fornito, blocchiamo i primi giorni di conseguenza.
    #   Es: se w ha fatto NOTTE il 6 dic (d=-1), allora g=0 e g=1 (7 e 8 dic)
    #   devono essere liberi (riposo post-notte che "sfora" l'inizio orizzonte).
    if prior_history:
        for (w, d), t_prec in prior_history.items():
            if w not in workers:
                continue
            if t_prec == NOTTE:
                # notte a d -> i due giorni dopo sono d+1 e d+2
                for gg in (d + 1, d + 2):
                    if 0 <= gg < GIORNI:
                        for t in TURNI:
                            model.add(shift[(w, gg, t)] == 0)
            if t_prec in (NOTTE, POMERIGGIO):
                # no consecutivi: niente mattina il giorno dopo
                gg = d + 1
                if 0 <= gg < GIORNI:
                    model.add(shift[(w, gg, MATTINA)] == 0)

    info = {
        "n_workers": n_workers,
        "workers": workers,
        "tipo": tipo,
        "standard": standard,
        "specializzati": specializzati,
        "caso": caso,
    }
    return model, shift, info


# SOLVE + estrazione schedule
_STATUS = {
    cp_model.OPTIMAL: "OPTIMAL", cp_model.FEASIBLE: "FEASIBLE",
    cp_model.INFEASIBLE: "INFEASIBLE", cp_model.UNKNOWN: "UNKNOWN",
    cp_model.MODEL_INVALID: "MODEL_INVALID",
}


def solve_core(model, shift, info, time_limit=30):
    """Risolve e ritorna (status_str, assign). assign[(w,g)] = turno | None."""
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_search_workers = 8
    status = solver.solve(model)
    assign = {}
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        for w in info["workers"]:
            for g in range(GIORNI):
                a = None
                for t in TURNI:
                    if solver.value(shift[(w, g, t)]) == 1:
                        a = t
                assign[(w, g)] = a
    return _STATUS[status], assign


if __name__ == "__main__":
    for caso in ("A", "B"):
        print("=" * 64)
        print(f"CORE - Caso {caso}")
        print("=" * 64)
        model, shift, info = build_core(caso=caso)
        status, assign = solve_core(model, shift, info, time_limit=60)
        print(f"  Lavoratori: {info['n_workers']} "
              f"(standard={len(info['standard'])}, "
              f"specializzati={len(info['specializzati'])})")
        print(f"  Status: {status}")

"""
Verificatore simbolico indipendente.
Dato uno schedule (assign[(w,g)] = turno | None), lo ispeziona dall'esterno e riporta ogni violazione dei vincoli hard. Non si fida del solver.

E' il nucleo del "verification agent" dell'architettura. I messaggi sono in linguaggio naturale, già pronti per il feedback verso il drafting agent (criticità C3).

Controlla: H1 copertura, H2 un turno/giorno, H3 no consecutivi, H4 riposo post-notte, H5 ore/settimana, H6 conteggio 25, H7 giorno di riposo settimanale.
"""

from core import (
    GIORNI, TURNI, MATTINA, POMERIGGIO, NOTTE, NOMI_TURNO,
    ORE, CARICO_25, MAX_ORE_SETTIMANA, TURNI_RICHIESTI, SETTIMANE,
    STANDARD, SPECIALIZZATO,
)


def verifica(assign, info, min_per_shift=2, min_standard=2, min_specializzati=1):
    """Ritorna la lista di violazioni (vuota = schedule legale)."""
    v = []
    workers = info["workers"]
    tipo = info["tipo"]
    caso = info["caso"]
    specializzati = info["specializzati"]

    # H1 - copertura
    for g in range(GIORNI):
        for t in TURNI:
            presenti = [w for w in workers if assign.get((w, g)) == t]
            if caso == "A":
                if len(presenti) < min_per_shift:
                    v.append(f"H1 COPERTURA: giorno {g} {NOMI_TURNO[t]}: "
                             f"{len(presenti)} < {min_per_shift} richiesti")
            else:
                spec_qui = [w for w in presenti if tipo[w] == SPECIALIZZATO]
                if len(spec_qui) < min_specializzati:
                    v.append(f"H1 SPEC: giorno {g} {NOMI_TURNO[t]}: "
                             f"{len(spec_qui)} specializzati < {min_specializzati}")
                if len(presenti) < min_standard + min_specializzati:
                    v.append(f"H1 TOT: giorno {g} {NOMI_TURNO[t]}: "
                             f"{len(presenti)} totali < {min_standard + min_specializzati}")

    # H2 - al più un turno al giorno 
    for w in workers:
        # H3 - no consecutivi: solo notte(g)->mattina(g+1) è a contatto fisico
        for g in range(GIORNI - 1):
            t = assign.get((w, g))
            if t == NOTTE and assign.get((w, g + 1)) == MATTINA:
                v.append(f"H3 CONSECUTIVI: lav {w} fa {NOMI_TURNO[t]} il giorno {g} "
                         f"e Mattina il giorno {g+1}")

        # H4 - riposo post-notte
        for g in range(GIORNI):
            if assign.get((w, g)) == NOTTE:
                for delta in (1, 2):
                    gg = g + delta
                    if gg < GIORNI and assign.get((w, gg)) is not None:
                        v.append(f"H4 RIPOSO: lav {w} fa Notte il giorno {g} ma lavora "
                                 f"{NOMI_TURNO[assign[(w,gg)]]} il giorno {gg} "
                                 f"(serve riposo a g+{delta})")

        # H5 - ore/settimana e H7 - giorno di riposo
        for si, s in enumerate(SETTIMANE):
            ore = sum(ORE[assign[(w, g)]] for g in s if assign.get((w, g)) is not None)
            if ore > MAX_ORE_SETTIMANA:
                v.append(f"H5 ORE: lav {w} settimana {si} = {ore}h > {MAX_ORE_SETTIMANA}")
            giorni_lavorati = sum(1 for g in s if assign.get((w, g)) is not None)
            if giorni_lavorati >= len(list(s)):
                v.append(f"H7 RIPOSO SETT: lav {w} settimana {si} senza giorni liberi")

        # H6 - conteggio 25
        carico = sum(CARICO_25[assign[(w, g)]] for g in range(GIORNI)
                     if assign.get((w, g)) is not None)
        if carico != TURNI_RICHIESTI:
            v.append(f"H6 CARICO: lav {w} carico {carico} != {TURNI_RICHIESTI}")

    return v


if __name__ == "__main__":
    from core import build_core, solve_core

    for caso in ("A", "B"):
        print("=" * 64)
        print(f"VERIFICA - Caso {caso}")
        print("=" * 64)
        model, shift, info = build_core(caso=caso)
        status, assign = solve_core(model, shift, info, time_limit=60)
        print(f"  Status solver: {status}")
        viol = verifica(assign, info)
        if not viol:
            print("  OK: schedule LEGALE, nessuna violazione su tutti i vincoli hard.")
        else:
            print(f"  {len(viol)} violazioni:")
            for x in viol[:8]:
                print("   -", x)

    # TEST NEGATIVO: il verificatore sa trovare gli errori? 
    print("\n" + "=" * 64)
    print("TEST NEGATIVO - schedule sporcato a mano (Caso A)")
    print("=" * 64)
    model, shift, info = build_core(caso="A")
    status, assign = solve_core(model, shift, info, time_limit=60)
    # sporchiamo: forziamo il lav 0 a fare mattina subito dopo una sua notte
    notti0 = [g for g in range(GIORNI) if assign.get((0, g)) == NOTTE]
    if notti0:
        gn = notti0[0]
        if gn + 1 < GIORNI:
            assign[(0, gn + 1)] = MATTINA   # viola H4 e H3 insieme
    viol = verifica(assign, info)
    sospette = [x for x in viol if x.startswith(("H3", "H4"))]
    print(f"  Violazioni H3/H4 rilevate dopo lo sporcamento: {len(sospette)} (atteso >0)")
    for x in sospette[:4]:
        print("   -", x)

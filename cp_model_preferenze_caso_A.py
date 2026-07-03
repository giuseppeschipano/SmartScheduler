"""
cp_model OR-Tools parziale - Codifica delle preferenze (Caso A)
Generato da SmartScheduler a partire dalle preferenze estratte dall'LLM. Questo frammento mostra come le soft preferences entrano nel modello CP-SAT come termini dell'obiettivo da massimizzare.
"""
from ortools.sat.python import cp_model

model = cp_model.CpModel()

# Le variabili decisionali shift[(w, g, t)] sono definite nel core:
# shift[(w, g, t)] = 1  se il lavoratore w fa il turno t nel giorno g
# Qui sotto si codificano i termini di SODDISFAZIONE delle preferenze, che concorrono all'obiettivo di fairness.


termini_soddisfazione = []   # contributi (lavoratore -> espressione)

# Lavoratore A (id=0) 
# A desidera il turno MATTINA (intensità 3)
for g in range(GIORNI):
    termini_soddisfazione.append(
        +3 * shift[(0, g, 0)])

# A evita il turno NOTTE (intensità 2)
for g in range(GIORNI):
    termini_soddisfazione.append(
        -2 * shift[(0, g, 2)])

# Lavoratore B (id=1) 
# B evita i giorni festivi (intensità 5)
for g in FESTIVI:
    for t in TURNI:
        termini_soddisfazione.append(
            -5 * shift[(1, g, t)])

# Lavoratore D (id=3) 
# D desidera il turno POMERIGGIO (intensità 3)
for g in range(GIORNI):
    termini_soddisfazione.append(
        +3 * shift[(3, g, 1)])

# D evita i giorni festivi (intensità 4)
for g in FESTIVI:
    for t in TURNI:
        termini_soddisfazione.append(
            -4 * shift[(3, g, t)])

# Lavoratore E (id=4) 
# E desidera il turno MATTINA (intensità 5)
for g in range(GIORNI):
    termini_soddisfazione.append(
        +5 * shift[(4, g, 0)])

# E evita il turno NOTTE (intensità 4)
for g in range(GIORNI):
    termini_soddisfazione.append(
        -4 * shift[(4, g, 2)])

# Lavoratore F (id=5) 
# F desidera il sabato libero (intensità 2)
# (giorno della settimana 5; g%7==5)
for g in range(GIORNI):
    if g % 7 == 5:
        for t in TURNI:
            termini_soddisfazione.append(
                -2 * shift[(5, g, t)])

# Lavoratore G (id=6) 
# G evita i giorni festivi (intensità 4)
for g in FESTIVI:
    for t in TURNI:
        termini_soddisfazione.append(
            -4 * shift[(6, g, t)])

# G desidera il turno NOTTE (intensità 3)
for g in range(GIORNI):
    termini_soddisfazione.append(
        +3 * shift[(6, g, 2)])

# La somma dei termini è la soddisfazione complessiva; il criterio di fairness (leximin) massimizza la soddisfazione del più svantaggiato, non la semplice somma.
# Preferenze totali codificate: 10
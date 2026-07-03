"""
cp_model OR-Tools PARZIALE - Codifica delle preferenze (Caso B)
Generato da SmartScheduler a partire dalle preferenze estratte
dall'LLM. Questo frammento mostra come le soft preferences entrano
nel modello CP-SAT come termini dell'obiettivo da massimizzare.
"""
from ortools.sat.python import cp_model

model = cp_model.CpModel()

# Le variabili decisionali shift[(w, g, t)] sono definite nel core:
# shift[(w, g, t)] = 1  se il lavoratore w fa il turno t nel giorno g
# Qui sotto si codificano i termini di SODDISFAZIONE delle preferenze, che concorrono all'obiettivo di fairness.

termini_soddisfazione = []   # contributi (lavoratore -> espressione)

# Lavoratore Std-A (id=0) 
# Std-A desidera il turno MATTINA (intensità 4)
for g in range(GIORNI):
    termini_soddisfazione.append(
        +4 * shift[(0, g, 0)])

# Std-A evita il turno NOTTE (intensità 2)
for g in range(GIORNI):
    termini_soddisfazione.append(
        -2 * shift[(0, g, 2)])

# Lavoratore Std-B (id=1)
# Std-B desidera il martedi libero (intensità 2)
# (giorno della settimana 1; g%7==1)
for g in range(GIORNI):
    if g % 7 == 1:
        for t in TURNI:
            termini_soddisfazione.append(
                -2 * shift[(1, g, t)])

# Std-B desidera il mercoledi libero (intensità 3)
# (giorno della settimana 2; g%7==2)
for g in range(GIORNI):
    if g % 7 == 2:
        for t in TURNI:
            termini_soddisfazione.append(
                -3 * shift[(1, g, t)])

# Lavoratore Std-D (id=3)
# Std-D desidera il turno POMERIGGIO (intensità 3)
for g in range(GIORNI):
    termini_soddisfazione.append(
        +3 * shift[(3, g, 1)])

# Std-D evita i giorni festivi (intensità 4)
for g in FESTIVI:
    for t in TURNI:
        termini_soddisfazione.append(
            -4 * shift[(3, g, t)])

# Lavoratore Std-F (id=5) 
# Std-F desidera il domenica libero (intensità 4)
# (giorno della settimana 6; g%7==6)
for g in range(GIORNI):
    if g % 7 == 6:
        for t in TURNI:
            termini_soddisfazione.append(
                -4 * shift[(5, g, t)])

# Lavoratore Spec-E (id=13) 
# Spec-E evita il turno NOTTE (intensità 4)
for g in range(GIORNI):
    termini_soddisfazione.append(
        -4 * shift[(13, g, 2)])

# Lavoratore Spec-F (id=14) 
# Spec-F desidera il turno MATTINA (intensità 4)
for g in range(GIORNI):
    termini_soddisfazione.append(
        +4 * shift[(14, g, 0)])

# Spec-F evita i giorni festivi (intensità 5)
for g in FESTIVI:
    for t in TURNI:
        termini_soddisfazione.append(
            -5 * shift[(14, g, t)])

# Lavoratore Spec-G (id=16) 
# Spec-G desidera il turno NOTTE (intensità 5)
for g in range(GIORNI):
    termini_soddisfazione.append(
        +5 * shift[(16, g, 2)])

# La somma dei termini è la soddisfazione complessiva; il criterio di fairness  massimizza la soddisfazione del più svantaggiato.

# Preferenze totali codificate: 11
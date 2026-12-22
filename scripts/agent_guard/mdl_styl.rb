# Styl pro mdl (markdownlint).
#
# `all` zapina vsechna vychozi pravidla; nize se pouze upresnuje styl
# projektu. Zadne pravidlo se tu nevypina — potlacovani varovani zakazuje
# AGENTS.md §2. Kdyz nejaky soubor pravidlo porusuje, opravuje se soubor.
all

# Vnorene odrazky odsazujeme o dve mezery, coz je bezna konvence Markdownu.
# Vychozi hodnota mdl teto konvenci neodpovida a hlasila by MD007 i u
# spravne odsazeneho seznamu.
rule 'MD007', :indent => 2

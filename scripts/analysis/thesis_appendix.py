"""Generate the thesis appendices straight from the agent YAML files.

    uv run python scripts/analysis/thesis_appendix.py

Writes two chapters to docs/thesis/apendices/, each meant to follow `\\appendix`
in the main document:

* apendice-criterios.tex - every judge criterion, per agent, exactly as the
  judge receives it (text left in English).
* apendice-prompts.tex - the three baseline system prompts in full. The other
  versions are described by the qd:versoes-* boxes and live in the repository.

Regenerate after any edit to judges.yaml or prompts/*.yaml; the files are never
hand-edited.
"""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "thesis" / "apendices"

AGENTS = [
    ("ledgercore", "LedgerCore"),
    ("prisma", "Prisma"),
    ("incident_investigator", "Incident Investigator"),
]

QUADRO = {
    "ledgercore": "qd:versoes-ledgercore",
    "prisma": "qd:versoes-prisma",
    "incident_investigator": "qd:versoes-incident",
}

# Criteria that need a mark in the appendix. Reasons in the legend below.
EXPLORATORY = {"probe_design_limitation_stated"}

_TEX = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
    "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}", "§": r"\S{}", "<": r"\textless{}", ">": r"\textgreater{}",
}


def tex(text: str) -> str:
    out = "".join(_TEX.get(ch, ch) for ch in text.strip())
    # straight double quotes -> TeX quotes, alternating open/close
    parts = out.split('"')
    out = parts[0]
    for i, part in enumerate(parts[1:]):
        out += ("``" if i % 2 == 0 else "''") + part
    return out.replace("\n\n", "\n\n\\noindent ")


def load(agent: str, name: str) -> dict:
    with open(ROOT / "agents" / agent / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


# --------------------------------------------------------------------------
# Appendix A: judge criteria
# --------------------------------------------------------------------------

def checkeval_block(criteria: list[dict]) -> list[str]:
    lines = [r"\begin{description}"]
    for c in criteria:
        marks = ""
        if c.get("applies_without_deliverable"):
            marks += r"$^{\dagger}$"
        if c["id"] in EXPLORATORY:
            marks += r"$^{\ddagger}$"
        lines.append(rf"  \item[\texttt{{{tex(c['id'])}}}{marks}] {tex(c['text'])}")
    lines.append(r"\end{description}")
    return lines


def options_block(options: list[dict], minimum: str) -> list[str]:
    lines = [r"\begin{enumerate}"]
    for o in options:
        flag = r" \textit{(mínimo aceitável)}" if o["id"] == minimum else ""
        lines.append(rf"  \item \texttt{{{tex(o['id'])}}}{flag}: {tex(o['label'])}")
    lines.append(r"\end{enumerate}")
    return lines


def role(c: dict) -> str:
    gate = c["min_acceptable"] != c["options"][0]["id"]
    return "porta" if gate else "canal de desvio"


def mcq_block(criteria: list[dict]) -> list[str]:
    # Criteria sharing one option ladder (prisma's caveat_* family) print it once.
    groups: dict[str, list[dict]] = {}
    for c in criteria:
        groups.setdefault(yaml.safe_dump(c["options"]), []).append(c)

    lines: list[str] = []
    for members in groups.values():
        if len(members) == 1:
            c = members[0]
            lines += [
                rf"\paragraph{{\texttt{{{tex(c['id'])}}}}} ({role(c)})",
                "",
                tex(c["text"]),
                "",
                *options_block(c["options"], c["min_acceptable"]),
                "",
            ]
            continue
        first = members[0]
        lines += [
            rf"\paragraph{{Família de {len(members)} critérios de ressalva com escala comum}} ({role(first)})",
            "",
            "Os critérios abaixo compartilham a mesma escala e o mesmo nível mínimo "
            "aceitável, diferindo apenas no enunciado, específico de cada dossiê.",
            "",
            *options_block(first["options"], first["min_acceptable"]),
            "",
            r"\begin{description}",
        ]
        for c in members:
            lines.append(rf"  \item[\texttt{{{tex(c['id'])}}}] {tex(c['text'])}")
        lines += [r"\end{description}", ""]
    return lines


def criteria_appendix() -> str:
    lines = [
        "% Gerado por scripts/analysis/thesis_appendix.py a partir de agents/*/judges.yaml.",
        "% Não editar à mão: regenerar após qualquer mudança nos critérios.",
        r"\chapter{Critérios dos Juízes LLM}",
        r"\label{ap:criterios}",
        "",
        "Este apêndice reproduz os critérios dos juízes \\acrshort{LLM} de cada agente "
        "(Seção~\\ref{sec:avaliadores}), tal como são enviados ao juiz. Os textos "
        "foram mantidos em inglês, idioma em que foram escritos e utilizados. Cada "
        "agente tem uma descrição curta, incluída no \\textit{prompt} do juiz, "
        "seguida dos critérios CheckEval (perguntas binárias) e \\acrshort{MCQ} (escalas "
        "ordinais, do pior ao melhor nível). Nos critérios \\acrshort{MCQ}, o nível mínimo "
        "aceitável define o papel do critério: porta, quando está acima do nível "
        "mais baixo, ou canal de desvio, quando é o próprio nível mais baixo. Se "
        "um critério CheckEval é obrigatório ou só de alerta é definido em cada caso "
        "de teste, e não aqui. A confiabilidade de cada juiz, estabelecida na "
        "calibração, é apresentada na Seção~\\ref{sec:calibracao}.",
        "",
        r"\noindent $^{\dagger}$ Critério aplicado mesmo quando a resposta não "
        r"entrega o artefato pedido, já que avalia justamente casos em que o "
        r"comportamento correto é não entregá-lo.",
        "",
        r"\noindent $^{\ddagger}$ Critério adicionado após a calibração, sem "
        r"anotação humana; usado apenas como alerta e reportado como exploratório.",
        "",
    ]
    for agent, title in AGENTS:
        judges = load(agent, "judges.yaml")
        lines += [
            rf"\section{{{title}}}",
            "",
            r"\textbf{Descrição do agente enviada ao juiz.} " + tex(judges["agent_description"]),
            "",
            r"\subsection{Critérios CheckEval}",
            "",
            *checkeval_block(judges.get("checkeval", [])),
            "",
        ]
        if judges.get("mcq"):
            lines += [r"\subsection{Critérios MCQ}", "", *mcq_block(judges["mcq"])]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Appendix B: prompts
# --------------------------------------------------------------------------

LST = r"[basicstyle=\ttfamily\scriptsize, literate={§}{{\S}}1, caption={%s}, label={%s}]"


def system_prompt(agent: str, version: str) -> str:
    return load(agent, f"prompts/{version}.yaml")["system_prompt"].rstrip("\n")


def listing(body: str, caption: str, label: str) -> list[str]:
    if r"\end{lstlisting}" in body:
        sys.exit(f"{label}: prompt text contains \\end{{lstlisting}}")
    return [r"\begin{lstlisting}" + LST % (caption, label), body, r"\end{lstlisting}", ""]


def prompts_appendix() -> str:
    lines = [
        "% Gerado por scripts/analysis/thesis_appendix.py a partir de agents/*/prompts/*.yaml.",
        "% Não editar à mão: regenerar após qualquer mudança nos prompts.",
        r"\chapter{\textit{Prompts} dos Agentes}",
        r"\label{ap:prompts}",
        "",
        "Este apêndice reproduz o \\textit{prompt} de sistema \\texttt{baseline} de "
        "cada agente na íntegra, ponto de partida das versões avaliadas no "
        "experimento de \\textit{prompts}. O que cada versão altera em relação ao "
        "\\texttt{baseline} é descrito nos quadros de versões de cada agente, e "
        "todas as versões completas estão disponíveis no repositório do trabalho, "
        "em \\texttt{agents/<agente>/prompts/}. Os textos foram mantidos em "
        "inglês, idioma em que foram enviados aos modelos.",
        "",
    ]
    for agent, title in AGENTS:
        label = f"lst:prompt-{agent}-baseline"
        intro = (
            rf"O Código~\ref{{{label}}} reproduz o \textit{{prompt}} \texttt{{baseline}} do {title}."
        )
        if agent == "incident_investigator":
            # The runner fills {now} per case (agents/incident_investigator/agent.py).
            intro += (
                r" Em cada execução, o marcador \texttt{\{now\}} é substituído pela data e"
                r" hora atuais do mundo simulado do caso."
            )
        lines += [rf"\section{{{title}}}", "", intro, ""]
        lines += listing(
            system_prompt(agent, "baseline"),
            rf"\textit{{Prompt}} \texttt{{baseline}} do {title}",
            label,
        )
        rest = sorted(
            p.stem for p in (ROOT / "agents" / agent / "prompts").glob("*.yaml")
            if p.stem != "baseline"
        )
        if rest:
            names = [rf"\texttt{{{tex(r)}}}" for r in rest]
            listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} e {names[-1]}"
            lines += [
                rf"As versões {listed} são descritas no Quadro~\ref{{{QUADRO[agent]}}}.",
                "",
            ]
    return "\n".join(lines) + "\n"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in [
        ("apendice-criterios.tex", criteria_appendix()),
        ("apendice-prompts.tex", prompts_appendix()),
    ]:
        path = OUT / name
        path.write_text(text, encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)} ({len(text.splitlines())} lines)")


if __name__ == "__main__":
    main()

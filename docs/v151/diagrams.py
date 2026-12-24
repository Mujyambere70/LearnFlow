from pathlib import Path
import subprocess


def graph(name, body):
    s = """digraph G {
 graph [bgcolor="white",pad=.13,nodesep=.27,ranksep=.42, dpi=185, fontname="Liberation Sans",splines=polyline]
 node [fontname="Liberation Sans",fontsize=13,shape=box,style="filled,rounded",fillcolor="#E9F5F2",color="#257367",fontcolor="#113E41",penwidth=1.2,margin="0.15,0.10"]
 edge [fontname="Liberation Sans",fontsize=11,color="#457576",arrowsize=.72,fontcolor="#273B51"]
 """ + body + "\n}"
    Path("qa8", name + ".dot").write_text(s)
    subprocess.run(
        ["dot", "-Tpng", "qa8/" + name + ".dot", "-o", "qa8/" + name + ".png"],
        check=True,
    )


graph(
    "gate",
    """
 a [label="Browser reports a pass"]
 b [label="Validate and record practice"]
 c [label="Question or deck quiz"]
 d [label="Server checks the answer"]
 e [label="Record independent check"]
 f [label="All lessons complete?",shape=diamond,style=filled]
 g [label="Coding course has a server check?",shape=diamond,style=filled]
 h [label="Keep progress only",fillcolor="#FAEAD8"]
 i [label="Issue course record once",fillcolor="#DCE8FA"]
 a -> b -> f
 c -> d -> e -> f
 f -> g [label="yes"]
 f -> h [label="no"]
 g -> h [label="no"]
 g -> i [label="yes"]
""",
)
graph(
    "storage",
    """
 a [label="Private offline page"]
 b [label="Scope matches saved user?",shape=diamond,style=filled]
 c [label="Hide or remove old data",fillcolor="#FAEAD8"]
 d [label="Read local changes"]
 e [label="Check current server session"]
 f [label="Validate user and operation ID"]
 g [label="Commit once",fillcolor="#DCE8FA"]
 h [label="Return prior result"]
 a -> b
 b -> c [label="no"]
 b -> d [label="yes"]
 d -> e [label="online"]
 e -> f [label="same user"]
 e -> c [label="signed out"]
 f -> g [label="new"]
 f -> h [label="duplicate"]
""",
)

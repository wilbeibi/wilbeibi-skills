------------------------------- MODULE SymToy -------------------------------
(***************************************************************************)
(* A toy for checking a checker's state-space reductions, not a protocol.  *)
(* Each process joins a FIFO queue, is granted, and leaves. Process ids    *)
(* are model values nested in a sequence (queue), a set (held), and a      *)
(* tuple (last), so a checker that permutes only top-level values gives a  *)
(* different count under SYMMETRY. SymToy*.cfg pin the distinct counts;   *)
(* scripts/test_tlc.sh fails when one moves.                               *)
(***************************************************************************)
EXTENDS Naturals, Sequences, TLC

CONSTANTS Procs, NoOne

VARIABLES queue, held, last

vars == <<queue, held, last>>

InQueue(p) == \E i \in 1..Len(queue) : queue[i] = p

TypeOK ==
    /\ queue \in Seq(Procs)
    /\ held \subseteq Procs
    /\ last \in ({<<NoOne, 0>>} \cup (Procs \X (0..2)))

Init ==
    /\ queue = <<>>
    /\ held = {}
    /\ last = <<NoOne, 0>>

Join(p) ==
    /\ ~InQueue(p) /\ p \notin held
    /\ queue' = Append(queue, p)
    /\ UNCHANGED <<held, last>>

\* The head is granted; `last` records who and how many were waiting.
Grant ==
    /\ queue # <<>>
    /\ held' = held \cup {Head(queue)}
    /\ queue' = Tail(queue)
    /\ last' = <<Head(queue), Len(queue) - 1>>

Leave(p) ==
    /\ p \in held
    /\ held' = held \ {p}
    /\ UNCHANGED <<queue, last>>

Next == Grant \/ \E p \in Procs : Join(p) \/ Leave(p)

Spec == Init /\ [][Next]_vars

Sym == Permutations(Procs)

\* The full state: a view equal to vars must give the count without one.
AllVars == vars

\* `last` replaced by the part a property might read: only whether anyone was granted.
DropLast == <<queue, held, last[1] # NoOne>>
=============================================================================

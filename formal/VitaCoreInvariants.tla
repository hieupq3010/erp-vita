---------------------------- MODULE VitaCoreInvariants ----------------------------
(* Mo hinh hoa: (1) vong doi Approval 2 cap tuan tu; (2) giu cho ton kho dong thoi.
   CHUA DUOC TLC CHAY (may phat trien thieu Java): can chay trong CI container. *)
EXTENDS Naturals, FiniteSets

CONSTANTS Requester, Approvers1, Approvers2, Q1, Q2, OnHand, MaxReq

ASSUME /\ Requester \notin (Approvers1 \cup Approvers2)
       /\ Q1 \in 1..Cardinality(Approvers1)
       /\ Q2 \in 1..Cardinality(Approvers2)
       /\ OnHand \in Nat /\ MaxReq \in Nat

VARIABLES status, level, acc1, acc2, reserved

vars == <<status, level, acc1, acc2, reserved>>

Init == /\ status = "PENDING"
        /\ level = 1
        /\ acc1 = {}
        /\ acc2 = {}
        /\ reserved = 0

(* Nguoi duyet u (khac nguoi tao) duyet cap hien tai *)
Approve1(u) == /\ status = "PENDING" /\ level = 1
               /\ u \in Approvers1 /\ u # Requester /\ u \notin acc1
               /\ acc1' = acc1 \cup {u}
               /\ level' = IF Cardinality(acc1') >= Q1 THEN 2 ELSE 1
               /\ UNCHANGED <<status, acc2, reserved>>

Approve2(u) == /\ status = "PENDING" /\ level = 2
               /\ u \in Approvers2 /\ u # Requester /\ u \notin acc2
               /\ acc2' = acc2 \cup {u}
               /\ status' = IF Cardinality(acc2') >= Q2 THEN "APPROVED" ELSE "PENDING"
               /\ UNCHANGED <<level, acc1, reserved>>

Reject(u) == /\ status = "PENDING"
             /\ u # Requester
             /\ ((level = 1 /\ u \in Approvers1) \/ (level = 2 /\ u \in Approvers2))
             /\ status' = "REJECTED"
             /\ UNCHANGED <<level, acc1, acc2, reserved>>

(* Giu cho FEFO: chi giu toi da phan con trong, khong bao gio vuot ton *)
Reserve(q) == /\ q \in 1..MaxReq
              /\ reserved < OnHand
              /\ reserved' = reserved + (IF q <= OnHand - reserved THEN q ELSE OnHand - reserved)
              /\ UNCHANGED <<status, level, acc1, acc2>>

Release(q) == /\ q \in 1..MaxReq /\ q <= reserved
              /\ reserved' = reserved - q
              /\ UNCHANGED <<status, level, acc1, acc2>>

(* Trang thai ket thuc: lap vo han de TLC khong bao deadlock gia *)
Terminated == /\ status # "PENDING" /\ UNCHANGED vars

Next == \/ \E u \in Approvers1 \cup Approvers2 \cup {Requester} : Approve1(u) \/ Approve2(u) \/ Reject(u)
        \/ \E q \in 1..MaxReq : Reserve(q) \/ Release(q)
        \/ Terminated

Spec == Init /\ [][Next]_vars /\ WF_vars(Next)

TypeOK == /\ status \in {"PENDING", "APPROVED", "REJECTED"}
          /\ level \in 1..2
          /\ acc1 \subseteq Approvers1 /\ acc2 \subseteq Approvers2
          /\ reserved \in 0..OnHand

NoSelfApproval == Requester \notin (acc1 \cup acc2)

ApprovedHasQuorum == status = "APPROVED" => (Cardinality(acc1) >= Q1 /\ Cardinality(acc2) >= Q2)

SequentialOrder == acc2 # {} => Cardinality(acc1) >= Q1

NoOversell == reserved <= OnHand

(* NoDeadlock: kiem tra qua co che deadlock mac dinh cua TLC (Terminated cho phep lap o trang thai cuoi) *)
=============================================================================

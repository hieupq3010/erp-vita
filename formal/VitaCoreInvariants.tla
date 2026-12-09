---------------------------- MODULE VitaCoreInvariants ----------------------------
(* Mo hinh hoa: (1) vong doi Approval 2 cap tuan tu co quorum + four-eyes;
   (2) giu cho ton kho (FEFO gom) cua CHINH chung tu dang cho duyet, dong thoi voi cac giu cho cua chung tu khac.
   Lien ket duyet - kho: chung tu bi REJECTED phai tra het giu cho; chung tu APPROVED moi duoc xuat kho (Consume).
   Khong gian trang thai huu han (Approvers/MaxReq/OnHand nho) de TLC chay < 2 phut trong CI.
   Chua duoc TLC chay tren may phat trien (thieu Java): CI job `tla` la noi kiem chung. *)
EXTENDS Naturals, FiniteSets

CONSTANTS Requester, Approvers1, Approvers2, Q1, Q2, OnHand, MaxReq

ASSUME /\ Requester \notin (Approvers1 \cup Approvers2)
       /\ Approvers1 \cap Approvers2 = {}
       /\ Q1 \in 1..Cardinality(Approvers1)
       /\ Q2 \in 1..Cardinality(Approvers2)
       /\ OnHand \in Nat /\ MaxReq \in Nat /\ MaxReq >= 1

VARIABLES status, level, acc1, acc2, stock, docRes, otherRes

vars == <<status, level, acc1, acc2, stock, docRes, otherRes>>

(* Tong da giu (cua chung tu nay + cua chung tu khac) *)
reserved == docRes + otherRes
free == stock - reserved

Init == /\ status = "PENDING"
        /\ level = 1
        /\ acc1 = {}
        /\ acc2 = {}
        /\ stock = OnHand
        /\ docRes = 0
        /\ otherRes = 0

(* Nguoi duyet u (khac nguoi tao, chua tung duyet o bat ky cap nao) duyet cap hien tai *)
Approve1(u) == /\ status = "PENDING" /\ level = 1
               /\ u \in Approvers1 /\ u # Requester /\ u \notin (acc1 \cup acc2)
               /\ acc1' = acc1 \cup {u}
               /\ level' = IF Cardinality(acc1') >= Q1 THEN 2 ELSE 1
               /\ UNCHANGED <<status, acc2, stock, docRes, otherRes>>

Approve2(u) == /\ status = "PENDING" /\ level = 2
               /\ u \in Approvers2 /\ u # Requester /\ u \notin (acc1 \cup acc2)
               /\ acc2' = acc2 \cup {u}
               /\ status' = IF Cardinality(acc2') >= Q2 THEN "APPROVED" ELSE "PENDING"
               /\ UNCHANGED <<level, acc1, stock, docRes, otherRes>>

(* Tu choi: ket thuc luong va tra het giu cho cua chung tu *)
Reject(u) == /\ status = "PENDING"
             /\ u # Requester
             /\ ((level = 1 /\ u \in Approvers1) \/ (level = 2 /\ u \in Approvers2))
             /\ status' = "REJECTED"
             /\ docRes' = 0
             /\ UNCHANGED <<level, acc1, acc2, stock, otherRes>>

(* Chung tu nay giu cho khi con cho duyet: chi giu toi da phan con trong, khong bao gio vuot ton *)
ReserveDoc(q) == /\ status = "PENDING" /\ docRes = 0
                 /\ q \in 1..MaxReq
                 /\ free > 0
                 /\ docRes' = IF q <= free THEN q ELSE free
                 /\ UNCHANGED <<status, level, acc1, acc2, stock, otherRes>>

(* Chung tu khac giu / tra cho tren cung kho *)
ReserveOther(q) == /\ q \in 1..MaxReq
                   /\ free > 0
                   /\ otherRes' = otherRes + (IF q <= free THEN q ELSE free)
                   /\ UNCHANGED <<status, level, acc1, acc2, stock, docRes>>

ReleaseOther(q) == /\ q \in 1..MaxReq /\ q <= otherRes
                   /\ otherRes' = otherRes - q
                   /\ UNCHANGED <<status, level, acc1, acc2, stock, docRes>>

(* Xuat kho chi sau khi APPROVED: giam ton va giam giu cho cung luc *)
Consume == /\ status = "APPROVED" /\ docRes > 0
           /\ stock' = stock - docRes
           /\ docRes' = 0
           /\ UNCHANGED <<status, level, acc1, acc2, otherRes>>

(* Trang thai ket thuc: lap vo han de TLC khong bao deadlock gia khi luong da dong va kho khong con viec *)
Terminated == /\ status # "PENDING" /\ UNCHANGED vars

Next == \/ \E u \in Approvers1 \cup Approvers2 \cup {Requester} : Approve1(u) \/ Approve2(u) \/ Reject(u)
        \/ \E q \in 1..MaxReq : ReserveDoc(q) \/ ReserveOther(q) \/ ReleaseOther(q)
        \/ Consume
        \/ Terminated

Spec == Init /\ [][Next]_vars /\ WF_vars(Next)

TypeOK == /\ status \in {"PENDING", "APPROVED", "REJECTED"}
          /\ level \in 1..2
          /\ acc1 \subseteq Approvers1 /\ acc2 \subseteq Approvers2
          /\ stock \in 0..OnHand
          /\ docRes \in 0..OnHand
          /\ otherRes \in 0..OnHand

NoSelfApproval == Requester \notin (acc1 \cup acc2)

(* Four-eyes: mot nguoi khong dem hai lan *)
DistinctApprovers == acc1 \cap acc2 = {}

ApprovedHasQuorum == status = "APPROVED" => (Cardinality(acc1) >= Q1 /\ Cardinality(acc2) >= Q2)

SequentialOrder == acc2 # {} => Cardinality(acc1) >= Q1

(* Duyet an toan: gom 4 tinh chat tren + bi tu choi thi khong con giu cho nao *)
ApprovalSafety == /\ NoSelfApproval
                  /\ DistinctApprovers
                  /\ ApprovedHasQuorum
                  /\ SequentialOrder
                  /\ (status = "REJECTED" => docRes = 0)

(* Khong ban lo: tong giu cho khong bao gio vuot ton, ton khong am *)
NoOversell == reserved <= stock

(* Khong ket: luong dang PENDING luon con it nhat mot nguoi duyet hop le chua duyet o cap hien tai.
   (Khong dung ENABLED vi TLC han che trong INVARIANT; kiem tra deadlock mac dinh cua TLC van bat.) *)
NoDeadlock == status = "PENDING" =>
                 IF level = 1 THEN Approvers1 \ acc1 # {} ELSE Approvers2 \ acc2 # {}
=============================================================================

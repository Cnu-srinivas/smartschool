"""Library: ~80 titles with copies, policies, members and every loan state."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.library import catalog, loans, members
from app.modules.library.models import LibraryFine, LibraryMemberType
from app.modules.library.schemas import (
    LibraryBookCreate,
    LibraryCopyUpdate,
    LibraryFinePay,
    LibraryFineWaive,
    LibraryIssueCreate,
    LibraryLostCreate,
    LibraryPolicyUpdate,
    LibraryReturnCreate,
    LibraryStaffMemberCreate,
    LibraryStudentMemberCreate,
)
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import current_year, staff_actor
from app.seeds.demo.extended._people import all_staff, demo_staff_id, demo_student_id, pupils

CLASSICS = [
    ("Pride and Prejudice", "Jane Austen", "Fiction"),
    ("Great Expectations", "Charles Dickens", "Fiction"),
    ("Oliver Twist", "Charles Dickens", "Fiction"),
    ("The Adventures of Tom Sawyer", "Mark Twain", "Fiction"),
    ("Treasure Island", "Robert Louis Stevenson", "Fiction"),
    ("Alice's Adventures in Wonderland", "Lewis Carroll", "Children"),
    ("The Jungle Book", "Rudyard Kipling", "Children"),
    ("Panchatantra Tales", "Vishnu Sharma (retold)", "Children"),
    ("Malgudi Days", "R. K. Narayan", "Fiction"),
    ("Swami and Friends", "R. K. Narayan", "Fiction"),
    ("The Room on the Roof", "Ruskin Bond", "Fiction"),
    ("The Blue Umbrella", "Ruskin Bond", "Children"),
    ("Wings of Fire", "A. P. J. Abdul Kalam", "Biography"),
    ("The Story of My Experiments with Truth", "M. K. Gandhi", "Biography"),
    ("Discovery of India", "Jawaharlal Nehru", "History"),
    ("A Brief History of Time", "Stephen Hawking", "Science"),
    ("The Selfish Gene", "Richard Dawkins", "Science"),
    ("Cosmos", "Carl Sagan", "Science"),
    ("Gitanjali", "Rabindranath Tagore", "Poetry"),
    ("The Little Prince", "Antoine de Saint-Exupery", "Children"),
    ("Around the World in Eighty Days", "Jules Verne", "Fiction"),
    ("Twenty Thousand Leagues Under the Sea", "Jules Verne", "Fiction"),
    ("Robinson Crusoe", "Daniel Defoe", "Fiction"),
    ("Gulliver's Travels", "Jonathan Swift", "Fiction"),
    ("Black Beauty", "Anna Sewell", "Children"),
    ("Heidi", "Johanna Spyri", "Children"),
    ("Little Women", "Louisa May Alcott", "Fiction"),
    ("Anne of Green Gables", "L. M. Montgomery", "Fiction"),
    ("The Secret Garden", "Frances Hodgson Burnett", "Children"),
    ("Kim", "Rudyard Kipling", "Fiction"),
    ("The Time Machine", "H. G. Wells", "Fiction"),
    ("The War of the Worlds", "H. G. Wells", "Fiction"),
    ("Godan", "Munshi Premchand", "Fiction"),
    ("Train to Pakistan", "Khushwant Singh", "Fiction"),
    ("India After Gandhi", "Ramachandra Guha", "History"),
    ("Oxford Advanced Learner's Dictionary", "Oxford University Press", "Reference"),
    ("Atlas of the World", "Oxford University Press", "Reference"),
    ("Manorama Year Book", "Malayala Manorama", "Reference"),
    ("Encyclopaedia of Science", "DK", "Reference"),
    ("Brief Answers to the Big Questions", "Stephen Hawking", "Science"),
]
TEXTBOOK_SUBJECTS = ["Mathematics", "Science", "English", "Hindi", "Social Science"]


async def seed_library(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await staff_actor(db, ctx, "Librarian")
    year = await current_year(db, ctx)
    on = ctx.today

    await members.update_policy(
        db,
        actor,
        LibraryMemberType.STUDENT,
        LibraryPolicyUpdate(
            max_books=3,
            loan_days=14,
            max_renewals=1,
            fine_per_day=Decimal("2.00"),
            max_fine=Decimal("100.00"),
            card_prefix="LS",
        ),
    )
    await members.update_policy(
        db,
        actor,
        LibraryMemberType.STAFF,
        LibraryPolicyUpdate(
            max_books=6,
            loan_days=30,
            max_renewals=3,
            fine_per_day=Decimal("1.00"),
            max_fine=Decimal("50.00"),
            card_prefix="LT",
        ),
    )

    # --- Catalogue: 40 classics + 40 textbooks (Class 1-8 x 5 subjects) -----------------------
    specs: list[tuple[str, str, str, int]] = [
        (t, a, s, 1 + (i % 4)) for i, (t, a, s) in enumerate(CLASSICS)
    ]
    for grade in range(1, 9):
        for subject in TEXTBOOK_SUBJECTS:
            specs.append((f"{subject} for Class {grade}", "NCERT", subject, 2))
    books = []
    copies_total = 0
    no_barcode = {3, 17, 29}  # a few titles whose copies were never labelled
    for i, (title, author, subject, copies) in enumerate(specs):
        detail = await catalog.create_book(
            db,
            actor,
            LibraryBookCreate(
                title=title,
                author=author,
                publisher="NCERT" if author == "NCERT" else "Demo Publishers",
                isbn=f"978-81-{7000 + i:04d}-{100 + (i * 7) % 900:03d}-{i % 10}",
                subject=subject,
                rack_no=f"R{1 + i % 12}-S{1 + i % 5}",
                price=Decimal(150 + (i * 37) % 600),
                acquired_on=on - timedelta(days=400 + i * 3),
                copy_count=copies,
            ),
        )
        if i not in no_barcode:
            for copy in detail.copies:
                await catalog.update_copy(
                    db, actor, copy.id, LibraryCopyUpdate(barcode=f"BC{copy.accession_no}")
                )
        books.append(detail)
        copies_total += len(detail.copies)

    # --- Members: ~60 students (incl. demo.student) + every staff member ---------------------
    rows = await pupils(db, ctx)
    student_ids = [p.student_id for p in rows]
    wanted = {demo_student_id(ctx), ctx.refs.get("student.transport")}
    picked = [s for s in student_ids if s in wanted]
    rest = [s for s in student_ids if s not in wanted]
    picked += ctx.rng.sample(rest, min(58, len(rest)))
    student_members: dict[int, int] = {}
    for sid in picked:
        if sid is None:
            continue
        read = await members.add_student_member(
            db, actor, LibraryStudentMemberCreate(student_id=sid), year
        )
        student_members[sid] = read.id
    staff_members: dict[int, int] = {}
    for staff in await all_staff(db, ctx):
        read = await members.add_staff_member(
            db, actor, LibraryStaffMemberCreate(staff_id=staff.id), year
        )
        staff_members[staff.id] = read.id

    # --- Loans -----------------------------------------------------------------------------
    copy_pool = {b.id: [c.id for c in b.copies] for b in books}
    book_order = [b.id for b in books]
    counts = dict.fromkeys(
        (
            "returned_on_time",
            "returned_late",
            "issued",
            "overdue",
            "lost",
            "fines_paid",
            "fines_waived",
        ),
        0,
    )
    member_ids = list(student_members.values())
    staff_ids = list(staff_members.values())

    def take(book_id: int) -> int:
        return copy_pool[book_id].pop()

    async def issue(member_id: int, book_id: int, issued_days_ago: int, loan_days: int) -> int:
        issued_on = on - timedelta(days=issued_days_ago)
        loan = await loans.issue_locked(
            db,
            actor,
            LibraryIssueCreate(
                member_id=member_id,
                copy_id=take(book_id),
                due_on=issued_on + timedelta(days=loan_days),
            ),
            issued_on,
        )
        return loan.id

    async def give_back(loan_id: int, days_ago: int) -> list[LibraryFine]:
        await loans.return_locked(
            db,
            actor,
            loan_id,
            LibraryReturnCreate(returned_on=on - timedelta(days=days_ago)),
            on,
        )
        await db.flush()
        return list(
            (await db.scalars(select(LibraryFine).where(LibraryFine.loan_id == loan_id))).all()
        )

    # The title with every copy out: the first 2-copy classic.
    full_book = next(b for b in books if len(b.copies) == 2)
    for member_id in member_ids[2:4]:
        await issue(member_id, full_book.id, 5, 14)
        counts["issued"] += 1
    ctx.refs["library.all_issued_book_id"] = full_book.id

    candidates = [b for b in book_order if b != full_book.id]
    cursor = 0

    def next_book() -> int:
        nonlocal cursor
        while True:
            book_id = candidates[cursor % len(candidates)]
            cursor += 1
            if copy_pool[book_id]:
                return book_id

    # Returned on time (history), 20 loans.
    for i in range(20):
        loan_id = await issue(member_ids[(i * 3) % len(member_ids)], next_book(), 60 + i, 14)
        await give_back(loan_id, 60 + i - 10)
        counts["returned_on_time"] += 1
        # The copy is back on the shelf: return it to the pool.
    # Returned late with a fine: one paid, one waived, one left unpaid.
    late = []
    for i in range(3):
        loan_id = await issue(member_ids[(5 + i) % len(member_ids)], next_book(), 45, 14)
        fines = await give_back(loan_id, 45 - 14 - (6 + i * 4))
        late.append(fines)
        counts["returned_late"] += 1
    await db.commit()
    if late[0]:
        await loans.pay_fine(
            db, actor, late[0][0].id, LibraryFinePay(paid_on=on - timedelta(days=2))
        )
        counts["fines_paid"] += 1
    if late[1]:
        await loans.waive_fine(
            db, actor, late[1][0].id, LibraryFineWaive(reason="First offence - waived by librarian")
        )
        counts["fines_waived"] += 1

    # demo.student: one overdue loan (11 days late) and one current loan.
    demo_member = student_members.get(demo_student_id(ctx) or -1)
    if demo_member is not None:
        await issue(demo_member, next_book(), 25, 14)
        counts["overdue"] += 1
        await issue(demo_member, next_book(), 3, 14)
        counts["issued"] += 1
    # Other overdue + current loans for students and staff.
    for i in range(4):
        await issue(member_ids[(10 + i) % len(member_ids)], next_book(), 20 + i * 3, 14)
        counts["overdue"] += 1
    for i in range(10):
        await issue(member_ids[(14 + i) % len(member_ids)], next_book(), 1 + i % 10, 14)
        counts["issued"] += 1
    teacher_member = staff_members.get(demo_staff_id(ctx, "demo.teacher") or -1)
    staff_loaners = ([teacher_member] if teacher_member else []) + staff_ids[:3]
    for member_id in staff_loaners:
        await issue(member_id, next_book(), 7, 30)
        counts["issued"] += 1

    # A lost copy (charged at the book price).
    lost_loan = await issue(member_ids[-1], next_book(), 40, 14)
    await db.commit()
    await loans.mark_lost(
        db,
        actor,
        lost_loan,
        LibraryLostCreate(reported_on=on - timedelta(days=4), note="Lost on the school trip"),
    )
    counts["lost"] += 1
    await db.commit()
    return {
        "books": len(books),
        "copies": copies_total,
        "student_members": len(student_members),
        "staff_members": len(staff_members),
        **counts,
    }

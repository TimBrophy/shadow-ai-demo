"""Deterministic fictional company (Kamino Mutual, a regional insurer): ~2,060 employees in 9 departments.

Names, emails and hostnames are synthetic. The company domain uses the reserved `.example` TLD.
Everything is derived from a seeded RNG, so the same seed always yields the same company.
"""
import random
from dataclasses import dataclass

DOMAIN = "kaminomutual.example"
COMPANY = "Kamino Mutual"

# department -> headcount (sums to 2060). Digital Business is last on purpose: users are numbered in this order, so appending keeps the 2,000 existing users and every seeded story as they were.
DEPARTMENTS = {
    "Engineering": 600, "Sales": 340, "Support": 300, "Operations": 330,
    "Marketing": 160, "Finance": 120, "HR": 80, "Legal": 70, "Digital Business": 60,
}

FIRST = ("Alex Sam Jordan Taylor Morgan Casey Riley Jamie Robin Quinn Avery Drew Kai Noor Mina Lena Tomas Marta Luca Sofia "
         "Jonas Elena Nikolai Priya Arjun Mei Hiro Yara Omar Leila Ivan Anja Pavel Greta Hugo Clara Mateo Ines Felix Nadia "
         "Oskar Petra Rafael Tessa Viktor Wanda Xavier Yusuf Zoe Anika Bruno Carla Dario Eva Fabio Gina Hanna Ilya Jana").split()
LAST = ("Meyer Schmidt Novak Rossi Dubois Silva Costa Jensen Larsen Nilsson Kowalski Horvat Petrov Ivanov Popescu Fischer "
        "Weber Wagner Becker Hoffmann Koch Richter Klein Wolf Neumann Braun Zimmermann Krause Lehmann Keller Huber Moser "
        "Bauer Roth Vogel Brandt Haas Engel Lang Ziegler Berg Lindqvist Andersen Hansen Mikkelsen Olsen Bakker Visser "
        "Janssen Peeters Maes Claes Martin Bernard Laurent Moreau Garcia Lopez Ruiz Santos Ferreira Almeida Oliveira "
        "Tanaka Sato Suzuki Kim Park Chen Wang Singh Patel Khan Haddad Nasser").split()

OS_BY_DEPT = {"Engineering": "macOS", "Marketing": "macOS"}  # others: Windows


@dataclass(frozen=True)
class User:
    idx: int
    first: str
    last: str
    email: str
    login: str          # what the SASE sees (same as email)
    dept: str
    host: str           # laptop hostname
    os: str
    ip: str             # corporate-VPN client IP
    is_manager: bool


def build_users(seed: int = 42):
    rng = random.Random(seed)
    users, used = [], set()
    idx = 0
    for dept, n in DEPARTMENTS.items():
        for i in range(n):
            while True:
                f, l = rng.choice(FIRST), rng.choice(LAST)
                email = f"{f}.{l}@{DOMAIN}".lower()
                if email not in used:
                    used.add(email)
                    break
                # collision: add a number
                email = f"{f}.{l}{rng.randint(2, 99)}@{DOMAIN}".lower()
                if email not in used:
                    used.add(email)
                    break
            os_ = OS_BY_DEPT.get(dept, "Windows")
            host = f"{dept[:3].upper()}-{f[0]}{l}".upper()[:14] + ("-MBP" if os_ == "macOS" else "-WIN")
            ip = f"10.{(idx // 250) + 20}.{idx % 250 + 1}.{rng.randint(2, 250)}"
            users.append(User(idx, f, l, email, email, dept, host, os_, ip, i % 12 == 0))
            idx += 1
    return users


def by_dept(users):
    d = {}
    for u in users:
        d.setdefault(u.dept, []).append(u)
    return d


if __name__ == "__main__":
    us = build_users()
    print(len(us), "users;", {k: len(v) for k, v in by_dept(us).items()})
    print(us[0]); print(us[1000])
    assert len({u.email for u in us}) == len(us) == sum(DEPARTMENTS.values())

# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
import unittest
from decimal import Decimal as D
from math import fsum
from scorepolicyaudit.core import AuditError, RULES
from scorepolicyaudit.withholding import allocate, budget

class Weights(unittest.TestCase):
    def test_rounding(self):
        self.assertEqual(budget(5, ".10"),1)
        self.assertEqual(budget(100,".145"),15)
        self.assertEqual(budget(5,".0999999999999999999999999999999999"),0)
        for n, r in ((0,0), (4,-0.1), (4,1.1), (4,'NaN')):
            with self.assertRaises(AuditError):
                budget(n,r)

    def test_equal_and_edges(self):
        for rule in RULES:
            for k in range(5):
                a=allocate((.3,)*4,.5,(rule,k/4))
                self.assertEqual(a.weights,(k/4,)*4)
                self.assertEqual(fsum(a.weights),k)
        self.assertIsNone(allocate((.5,.7),.5,("Highest-below",.5)).weights)
        self.assertEqual(allocate((.5,.7),.5,("Highest-below",0)).weights,(0,0))

    def test_exact_ties(self):
        a=allocate((D(".4"),D(".6"),D(".600000000000000000000000000000001")),D(".5"),("Closest",".34"))
        self.assertEqual(a.weights,(.5,.5,0))
        self.assertEqual((a.strict,a.m,a.d),(0,2,1))
        with self.assertRaises(AuditError):
            allocate((1,0),.5,("anything",0))
        with self.assertRaises(AuditError):
            allocate((-1.7e308,-1.6e308),1.7e308,("Closest",.5))
        with self.assertRaises(AuditError):
            budget(4,"0__.5")

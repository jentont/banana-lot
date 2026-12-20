import unittest
from math import comb
from games import PLINKO,PAYOUT,ODDS,names
from store import Store
from tickets import resolve

class Updates(unittest.TestCase):
    def test_reserve_once(self):
        db=Store(':memory:')
        self.addCleanup(db.db.close)
        s=db.load(7)
        s['balance']=600
        with db.db:db.save(7,s)
        db.withdrawals=False
        with self.assertRaises(ValueError):db.handle(7,'withdraw',1,'demo')
        db.withdrawals=True
        db.handle(7,'withdraw',2,'demo')
        db.handle(7,'submit 500',3,'demo')
        self.assertEqual(db.load(7)['balance'],600)
        db.handle(7,'reserve',6,'demo')
        self.assertEqual(db.load(7)['balance'],100)
        with self.assertRaises(ValueError):resolve(db,9,1,'paid','',False)
        resolve(db,1,1,'rejected','',True)
        with self.assertRaises(ValueError):resolve(db,1,1,'rejected','',True)
        self.assertEqual(db.load(7)['balance'],600)
        db.handle(7,'withdraw',4,'demo')
        db.handle(7,'submit 500',5,'demo')
        db.handle(7,'reserve',7,'demo')
        with self.assertRaises(ValueError):resolve(db,1,2,'paid','',True)
        resolve(db,1,2,'approved','',True)
        with self.assertRaises(ValueError):resolve(db,2,2,'paid','',True,'approved')
        with self.assertRaises(ValueError):resolve(db,2,2,'rejected','',True)
        resolve(db,1,2,'paid','',True,'approved')
        with self.assertRaises(ValueError):resolve(db,1,2,'rejected','',True,'approved')
        self.assertEqual(db.load(7)['balance'],100)

    def test_default_returns(self):
        self.assertNotIn('roulette',names)
        self.assertEqual(len(names),10)
        self.assertLess(sum(comb(8,i)*m for i,m in enumerate(PLINKO)),25600)
        for game,odds in ODDS.items():
            self.assertLess(sum(p*m for p,m in zip(odds,PAYOUT[game])),10000)

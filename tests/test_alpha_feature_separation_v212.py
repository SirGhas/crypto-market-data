import unittest
from decimal import Decimal as D
from engine.alpha_feature_separation_v212 import features
from engine.alpha_body_levels_v212 import extract

class AuditRegression(unittest.TestCase):
    def test_prebirth_excluded_and_full_median(self):
        bars=[(i*14400,D(10),D(11),D(9),D(10),D(1)) for i in range(21)]
        z={'body_level':'10','type':'support','events':[{'response_atr':'9'}],
           'body_pivot_count':1,'confirmed_approach_rejections':10,
           'confirmed_at_epoch':21*14400,'median_response_atr_all':'2'}
        f=features(z,bars,D('.1'))
        self.assertEqual(f['touch_episodes'],0)
        self.assertEqual(f['median_response_atr'],'2')
    def test_bounded_groups_and_confirmation(self):
        bars=[]
        for i in range(90):
            c=D(100)+D(i%5)
            bars.append((i*14400,c,c+1,c-1,c,D(1)))
        snap=extract('4h',bars)
        self.assertIn('atr14_wilder_research',snap)
        for z in snap['candidates']:
            self.assertLessEqual(D(z['zone_high'])-D(z['zone_low']),D(snap['tolerance'])+D('.00000002'))
            self.assertTrue(all(e['start_epoch']>=z['confirmed_at_epoch'] for e in z['events']))

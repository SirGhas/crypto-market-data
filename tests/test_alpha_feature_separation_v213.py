import unittest
from decimal import Decimal as D
from engine.alpha_feature_separation_v213 import features

class MissingExposureTests(unittest.TestCase):
    def test_missing_versus_zero(self):
        bars=[(i*14400,D(10),D(11),D(9),D(10),D(1)) for i in range(21)]
        z={'body_level':'20','type':'resistance','events':[],
           'body_pivot_count':1,'confirmed_approach_rejections':0,
           'confirmed_at_epoch':21*14400,'median_response_atr_all':None}
        self.assertIsNone(features(z,bars,D('.1'))['touch_episodes'])
        z['confirmed_at_epoch']=20*14400
        self.assertEqual(features(z,bars,D('.1'))['touch_episodes'],0)

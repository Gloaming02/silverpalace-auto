import unittest
from unittest.mock import patch
import campaign as c

def screen(*names):
    return [dict(t=name,cx=1600+i*30,cy=60 if i==0 else 980) for i,name in enumerate(names)]


class RewardTests(unittest.TestCase):
    def run_pages(self, *pages):
        with patch.object(c, 'f8', return_value=False), patch.object(c,'watchdog'), \
             patch.object(c.sys,'argv',['test','--one','--rewards']), \
             patch.object(c.look,'look', side_effect=[(p,) for p in pages]), \
             patch.object(c,'log'), patch.object(c,'click') as click:
            c._main()
            return [call.args[0] for call in click.call_args_list]

    def test_low(self):
        self.assertEqual(self.run_pages(screen('4/300','竞秘失败','重新挑战','领取奖励')), [])
        self.assertEqual(self.run_pages(screen('0/300','跳过','领取奖励')), [1630])

    def test_enough(self):
        self.assertEqual(self.run_pages(screen('5/300','跳过','领取奖励'),
                                        screen('结算','退出','重新挑战')), [1660])

    def test_cancel_only(self):
        page=screen('未知','跳过','领取奖励')
        self.assertEqual(self.run_pages(page,screen('购买铁币','取消','确认'),page),[1660,1630,1630])
        self.assertEqual(self.run_pages(page,screen('补充','确认')),[1660])


if __name__=='__main__':
    unittest.main()

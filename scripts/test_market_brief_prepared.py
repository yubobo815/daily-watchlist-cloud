import copy
import hashlib
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from probe_market_brief_drive import DOC_MIME, FOLDER_MIME, ProbeError
from verify_prepared_brief_source import newest_report, verify

ROOT, MONTH, REPORT = 'root_fixture_123', 'month_fixture_123', 'report_fixture_123'
NOW = datetime(2026, 10, 31, 5, tzinfo=timezone.utc)


class Fixture:
    def __init__(self):
        self.brief = json.loads((Path(__file__).parent/'fixtures/market-brief-independent.json').read_text())
        self.brief.pop('provenance', None)
        self.brief.update(session_date='2026-10-30', issued_at='2026-10-30T22:45:35.798Z')
        f = self.brief['forecast']
        f.update(id=f'drive:{REPORT}#us-original-outlook', evaluates_at='2026-11-04T21:00:00Z',
                 reference_close=7580.07, lower_bound=7480, upper_bound=7680,
                 probabilities={'bull':24,'base':43,'bear':33}, completed_sample=8)
        self.raw = ('8 个已结算窗口\n# 美股盘后日报 — 美国周五 30 Oct 2026 交易时段\n'
                    '## 9. 展望（Mon 2 – Wed 4 Nov，参考收盘 SPX 7,580.07）\n'
                    '| Bull | 24% | >7,680 |\n| Base | 43% | 7,480–7,680 |\n| Bear | 33% | <7,480 |\n'
                    '## 10. 预测记录\n## 今日澳股\n99 个已结算窗口\n').encode()
        self.brief['sources'] = [{'label':'Original report','url':f'https://drive.google.com/file/d/{REPORT}/view',
                                 'modified_at':self.brief['issued_at']},
                                {'label':'Treasury','url':'https://home.treasury.gov/'}]
        self.rehash()
        self.metadata = {
            ROOT: {'id':ROOT,'mimeType':FOLDER_MIME,'capabilities':{'canEdit':False,'canAddChildren':False}},
            MONTH: {'id':MONTH,'name':'2026-10','mimeType':FOLDER_MIME,'parents':[ROOT], 'capabilities':{'canEdit':False,'canAddChildren':False}},
            REPORT: {'id':REPORT,'name':'2026-10-31.md','mimeType':'text/markdown','parents':[MONTH],
                     'modifiedTime':self.brief['issued_at'],'capabilities':{'canEdit':False}}
        }

    def rehash(self):
        ref = {'id':REPORT,'modified_at':self.brief['issued_at'],'sha256':hashlib.sha256(self.raw).hexdigest()}
        self.brief['provenance'] = {'report':ref,'forecast':copy.deepcopy(ref)}

    def get(self, key, *, media=False):
        return self.raw if media else copy.deepcopy(self.metadata[key])

    def list_children(self, key):
        return [copy.deepcopy(v) for v in self.metadata.values() if key in v.get('parents', [])]

    def verify(self):
        return verify(self, ROOT, self.brief, NOW)


class PreparedSourceTests(unittest.TestCase):
    def test_native_doc_export_verifies_exact_bytes_and_stable_version(self):
        s = Fixture()
        name = 'US_AI_Daily_2026-10-31_US-2026-10-30_v1'
        s.metadata[REPORT].update(name=name+'.md', mimeType=DOC_MIME, version='8', trashed=False)
        s.brief['issued_at'] = '2026-10-30T22:45:00Z'
        s.brief['forecast']['id'] = 'IND-2026-10-31-3D-v1'
        raw = ('# 美股与 AI 每日研究报告（AM）— 2026-10-31（美东会话：2026-10-30）\n'
               f'- **Report\\_ID**: `{name}`  \n'
               '- **Publication\\_Timestamp**: `2026-10-31 09:45:00 AEDT` (`2026-10-30 18:45:00 EDT` / `2026-10-30T22:45:00Z`)  \n'
               '- **Covered\\_US\\_Session**: `Friday, 2026-10-30`（官方收盘）  \n'
               '## 9\\. 预测与验证闭环（Forecast & Verification Loop）\n'
               '### 9.1 到期预测评分与深度复盘：`IND-2026-10-28-3D-v1`（目标会话：`2026-10-30 16:00 EDT`）\n'
               '- **8 窗口累计校准账本更新**：  \n'
               '### 9.2 新立 3 日指数预测卡：`IND-2026-10-31-3D-v1`（目标会话：`2026-11-04 16:00 EST`）\n'
               '5. **固定格式机器可读预测卡（Machine-Readable Forecast Block）**：\n\n```\n'
               'Forecast_ID: IND-2026-10-31-3D-v1\nIndex: S&P 500 (.INX)\nSource_US_Session: 2026-10-30\n'
               'Reference_Close_S0: 7580.07\nTarget_Window: 2026-11-04 16:00 America/New_York (2026-11-04T21:00:00Z)\n'
               'Lower_Bound: 7480\nUpper_Bound: 7680\nPublished_Probabilities (Bull/Base/Bear): 24% / 43% / 33%\n```\n'
               '### 9.3 活跃未到期 3 日预测卡追踪账本\n')
        s.export_markdown = lambda key: s.raw
        for old, new in [('', ''), ('新立', '修订'), ('24%', '25%'), ('7480', '7479'),
                         ('8 窗口', '9 窗口'), ('18:45:00 EDT', '18:46:00 EDT'),
                         ('Source_US_Session: 2026-10-30', 'Source_US_Session: 2026-10-29')]:
            s.raw = (raw.replace(old, new) if old else raw).encode()
            s.rehash()
            for ref in s.brief['provenance'].values():
                ref['modified_at'] = s.metadata[REPORT]['modifiedTime']
            if old:
                with self.subTest(old=old), self.assertRaises(ProbeError):
                    s.verify()
            else:
                self.assertTrue(s.verify()['source_verified'])
                s.export_markdown = lambda key: s.raw + b'\n'
                with self.assertRaisesRegex(ProbeError, 'checksum'):
                    s.verify()
                def changed(key):
                    s.metadata[key]['version'] = '9'
                    return s.raw
                s.export_markdown = changed
                with self.assertRaisesRegex(ProbeError, 'changed during export'):
                    s.verify()
                s.export_markdown = lambda key: s.raw

    def test_am_original(self):
        s = Fixture()
        s.metadata[REPORT]['name'] = 'US_AI_Daily_2026-10-31_US-2026-10-30_v1.md'
        s.brief['forecast']['id'] = 'IND-2026-10-31-3D-v1'
        raw = ('# US & AI 每日研究报告（AM）— 美股 2026-10-30（周五）收盘 → 墨尔本 2026-10-31（周六）\n'
               '## 3. 三日标普 500 预测（NEW）与澳洲条件展望\n### 3.1 预测块\n'
               'Forecast ID: IND-2026-10-31-3D-v1\nIssued: 2026-10-31 09:45:35 AEDT / 2026-10-30 18:45:35 EDT\n'
               'Source US session: 2026-10-30\nReference S&P 500: 7580.07\n'
               'Target session: 2026-11-04 16:00 America/New_York (2026-11-04T21:00:00Z)\n'
               'Lower bound: 7480\nUpper bound: 7680\nStatus: NEW\n'
               '| Bull | >7680 | 24% |\n| Base | 7480–7680 (inclusive) | 43% |\n| Bear | <7480 | 33% |\n'
               '## 9. 历史预测账本\n### 9-C 累计序列\n累计：8 个窗口，合计 5.7。\n')
        s.brief['issued_at'] = '2026-10-30T22:45:35Z'
        s.rehash()
        s.brief['provenance']['report']['modified_at'] = s.metadata[REPORT]['modifiedTime']
        s.brief['provenance']['forecast']['modified_at'] = s.metadata[REPORT]['modifiedTime']
        s.raw = raw.encode()
        for old, new in [('', ''), ('Status: NEW', 'Status: REVISED'), ('24%', '25%'), ('8 个窗口', '9 个窗口'), ('inclusive', 'exclusive')]:
            s.raw = (raw.replace(old, new) if old else raw).encode()
            for ref in s.brief['provenance'].values():
                ref['sha256'] = hashlib.sha256(s.raw).hexdigest()
            if old:
                with self.subTest(old=old), self.assertRaises(ProbeError):
                    s.verify()
            else:
                self.assertTrue(s.verify()['source_verified'])
                revised_heading = raw.replace('三日标普 500 预测（NEW）与澳洲条件展望', '预测（标普 500 三个交易日）与澳洲展望').replace('预测块\n', '预测卡（`IND-2026-10-31-3D-v1`）\n```\n').replace('Status: NEW\n', 'Status: NEW\n```\n')
                s.raw = revised_heading.encode()
                for ref in s.brief['provenance'].values():
                    ref['sha256'] = hashlib.sha256(s.raw).hexdigest()
                self.assertTrue(s.verify()['source_verified'])

    def test_am_section_six_original_and_tampering(self):
        s = Fixture()
        s.metadata[REPORT]['name'] = 'US_AI_Daily_2026-10-31_US-2026-10-30_v1.md'
        s.brief['issued_at'] = '2026-10-30T22:45:00Z'
        s.brief['forecast']['id'] = 'IND-2026-10-31-3D-v1'
        raw = ('# 2026-10-31 墨尔本早盘 / 2026-10-30 美股收盘 AI 与宏观每日研究报告（US_AI_Daily_2026-10-31_US-2026-10-30_v1）\n'
               '- **报告生成时间**：2026-10-31 09:45 AEDT（Australia/Melbourne, UTC+11）/ 2026-10-30 18:45 EDT（America/New_York, UTC-4）/ 2026-10-30T22:45:00Z\n'
               '- **基准美股交易日（Completed US Session）**：2026-10-30（官方收盘）\n'
               '## 6. 量化预测卡与到期核算（Quantitative Forecast Card & Due Forecast Scoring）\n'
               '### 6.1 到期预测核验与 Brier 评分（Due Forecast Verification: IND-2026-10-28-3D-v1）\n'
               '- **历史累计 Brier Score 台账更新（8 个已评分窗口）[计算]**：\n'
               '### 6.2 新一期 3 交易日预测卡生成（New Forecast Card: IND-2026-10-31-3D-v1）\n'
               '#### （4）标准化机器可解析预测卡（Standardized Parse Block）\n\n'
               'Forecast ID: IND-2026-10-31-3D-v1\nTarget asset: S&P 500 (.INX)\nReference S&P 500: 7580.07\n'
               'Horizon: 3 US trading days (2026-11-02, 2026-11-03, 2026-11-04)\n'
               'Target session: 2026-11-04 16:00 America/New_York (2026-11-04T21:00:00Z)\n'
               'Lower bound: 7480\nUpper bound: 7680\nBull (> 7680): 24%\nBase (7480 - 7680): 43%\nBear (< 7480): 33%\n'
               '### 6.3 历史预测卡追踪与累计 Brier Score 台账（Forecast Ledger）\n'
               '| IND-2026-10-28-3D-v1 | 2026-10-28 AM | 7500 | 2026-10-30 | 7400 | 7600 | 25% / 40% / 35% | 7580.07 | Base | 0.5 | 0.7 (8) | SCORED (今日新增) |\n')
        for old, new in [('', ''), ('New Forecast Card:', 'Revised Forecast Card:'),
                         ('24%', '25%'), ('Base (7480', 'Base (7479'), ('> 7680', '>= 7680'),
                         ('8 个已评分', '9 个已评分'), ('0.7 (8)', '0.7 (9)'),
                         ('18:45 EDT', '18:46 EDT'), ('2026-11-04T21:00:00Z', '2026-11-04T20:00:00Z'),
                         ('Target asset: S&P 500 (.INX)', 'Target asset: Nasdaq'),
                         ('Forecast ID: IND-', 'Forecast ID: IND-2026-10-31-3D-v1\nForecast ID: IND-')]:
            s.raw = (raw.replace(old, new) if old else raw).encode()
            s.rehash()
            for ref in s.brief['provenance'].values():
                ref['modified_at'] = s.metadata[REPORT]['modifiedTime']
            if old:
                with self.subTest(old=old), self.assertRaises(ProbeError):
                    s.verify()
            else:
                self.assertTrue(s.verify()['source_verified'])

    def test_section_nine_bullets_and_cumulative_sample(self):
        s = Fixture()
        s.raw = ('累计美股 Brier 现为 **0.721（8 个窗口，5.768/8）**\n'
                 '# 美股盘后日报 — 美国周五 30 Oct 2026 交易时段\n'
                 '## 9. 展望：Mon 2 – Wed 4 Nov 2026（参考 SPX 7,580.07）\n'
                 '- **Bull 24%**（收盘 **>7,680**，反弹）\n'
                 '- **Base 43%**（**7,480–7,680**，震荡）\n'
                 '- **Bear 33%**（收盘 **<7,480**，续跌）\n'
                 '## 10. 往绩\n## 今日澳股\n').encode()
        s.rehash()
        self.assertTrue(s.verify()['source_verified'])
        s.raw = s.raw.replace(b'/8', b'/9')
        s.rehash()
        with self.assertRaises(ProbeError):
            s.verify()

    def paragraph_fixture(self):
        s = Fixture()
        s.raw = ('8 个已结算原始窗口\n# 美股盘后日报 — 美国周五 30 Oct 2026 交易时段\n'
                 '## 4. 新美股展望：Mon 2 – Wed 4 Nov 2026（按 Wed 4 Nov 收盘判定，参考 SPX 7,580.07）\n'
                 '- Bull 24%（收盘 >7,680，回升）/ Base 43%（7,480–7,680）/ Bear 33%（收盘 <7,480，下跌）。\n'
                 '## 5. AI 核心表\n## 7. 今日澳股预测修正\n'
                 'Bull 99%（收盘 >9,999）/ Base 0%（1–9,999）/ Bear 1%（收盘 <1）\n').encode()
        s.rehash()
        return s

    def test_paragraph_original_preserves_all_source_gates(self):
        s = self.paragraph_fixture()
        self.assertTrue(s.verify()['source_verified'])
        for key, value in (('reference_close',7581),('lower_bound',7479),('upper_bound',7681),
                           ('completed_sample',99),('evaluates_at','2026-11-05T21:00:00Z')):
            s = self.paragraph_fixture(); s.brief['forecast'][key] = value
            with self.subTest(key=key), self.assertRaises(ProbeError): s.verify()
        s = self.paragraph_fixture(); s.brief['forecast']['probabilities'].update(bull=25,base=42)
        with self.assertRaises(ProbeError): s.verify()

    def test_paragraph_rejects_revisions_missing_duplicate_and_wrong_layout(self):
        for old, new in [('新美股展望','美股预测修正'), ('Bear 33%','Other 33%'),
                         ('收盘 >7,680','盘中 >7,680'),
                         ('## 5.', '- Bull 24%（收盘 >7,680）\n## 5.')]:
            s = self.paragraph_fixture(); s.raw = s.raw.replace(old.encode(), new.encode()); s.rehash()
            with self.subTest(change=new), self.assertRaises(ProbeError): s.verify()
        s = self.paragraph_fixture()
        s.raw += ('\n## 9. 展望（Mon 2 – Wed 4 Nov，参考收盘 SPX 7,580.07）\n'
                  '| Bull | 24% | >7,680 |\n').encode(); s.rehash()
        with self.assertRaises(ProbeError): s.verify()

    def test_monthly_original_and_short_horizon(self):
        s=Fixture()
        self.assertTrue(s.verify()['source_verified'])
        self.assertNotIn('raw', s.verify())

    def test_hash_timestamp_permissions_and_parent_fail_closed(self):
        for kind in ('hash','time','write','parent','root_write','month_parent'):
            s=Fixture()
            if kind=='hash': s.raw+=b'changed'
            if kind=='time': s.metadata[REPORT]['modifiedTime']='2026-10-31T01:00:00Z'
            if kind=='write': s.metadata[REPORT]['capabilities']['canEdit']=True
            if kind=='parent': s.metadata[REPORT]['parents']=['outside_folder_123']
            if kind=='root_write': s.metadata[ROOT]['capabilities']['canAddChildren']=True
            if kind=='month_parent': s.metadata[MONTH]['parents']=['outside_folder_123']
            with self.subTest(kind=kind), self.assertRaises(ProbeError): s.verify()

    def test_forecast_numbers_cannot_be_rewritten(self):
        for key, value in (('reference_close',7581),('lower_bound',7479),('upper_bound',7681),
                           ('completed_sample',99),('evaluates_at','2026-11-05T21:00:00Z')):
            s=Fixture(); s.brief['forecast'][key]=value
            with self.subTest(key=key), self.assertRaises(ProbeError): s.verify()
        s=Fixture(); s.brief['forecast']['probabilities'].update(bull=25,base=42)
        with self.assertRaises(ProbeError): s.verify()

    def test_latest_daily_not_weekly_or_preview(self):
        s=Fixture()
        for key,name in [('weekly','2026-10-31-weekly.md'),('preview','2026-10-31-PM.md')]:
            s.metadata[key]=dict(s.metadata[REPORT],id=key,name=name)
        self.assertTrue(s.verify()['source_verified'])
        s.metadata['new']=dict(s.metadata[REPORT],id='new_report_fixture_123',name='2026-10-31-v2.md')
        with self.assertRaises(ProbeError): s.verify()

    def test_duplicate_and_source_changes_rejected(self):
        s=Fixture(); s.metadata['dup']=dict(s.metadata[REPORT],id='dup')
        with self.assertRaisesRegex(ProbeError,'Ambiguous'): s.verify()
        s=Fixture(); original=s.get
        def changed(key, *, media=False):
            result=original(key,media=media)
            if media: s.metadata[key]['modifiedTime']='2026-10-31T01:00:00Z'
            return result
        s.get=changed
        with self.assertRaisesRegex(ProbeError,'changed during'): s.verify()

    def test_private_fields_and_non_us_report_rejected(self):
        s=Fixture(); s.brief['holdings']='private'
        with self.assertRaises(ProbeError): s.verify()
        s=Fixture(); s.raw=s.raw.replace('美股盘后日报'.encode(),'澳股盘后日报'.encode());s.rehash()
        with self.assertRaises(ProbeError): s.verify()

    def test_month_rollover_reads_previous_month(self):
        s=Fixture()
        month, report=newest_report(s,ROOT,datetime(2026,11,1,5,tzinfo=timezone.utc))
        self.assertEqual((month,report['id']),(MONTH,REPORT))


if __name__=='__main__': unittest.main()

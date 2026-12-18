"""Synthetic accounting and fail-closed controls; none represents vessel measurements."""
import copy
import hashlib
import json
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path
from inventory_join import CASE_KEYS, PHYSICAL, reconcile

class InventoryJoinTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        (self.root/'fixture.txt').write_text('SYNTHETIC DOCUMENT ONLY. No CAD or signed authority.\n')
        sha=hashlib.sha256((self.root/'fixture.txt').read_bytes()).hexdigest()
        ev={'file_id':'synthetic','object_or_record':'SYNTHETIC record 1','reviewer':'SYNTHETIC reviewer'}
        doc={'schema':'M130-physical-inventory-join/1','project':'M130','scope':'DOCUMENTARY_REVIEW_ONLY',
             'G0':'HOLD','physical_release':False,
             'evidence_files':{'synthetic':{'path':'fixture.txt','revision':'SYNTHETIC R00','role':'SYNTHETIC ONLY','sha256':sha}},'cases':[]}
        for cid,(topology,side) in CASE_KEYS.items():
            doc['cases'].append({'case_id':cid,'topology':topology,'side':side,'physical_release':False,
                'frame':{'frame_id':'SYNTHETIC_FRAME','units':'m','axes':'signed X/Y/Z synthetic','origin_and_vertical_datum':'synthetic zero',
                         'signed_frame_evidence':copy.deepcopy(ev),'geometry_evidence':copy.deepcopy(ev)},
                'loading_case_id':'SYNTHETIC_LOADING','support_condition_id':'SYNTHETIC_SUPPORT','selected_package_revision':'SYNTHETIC_PKG_R00',
                'account_schedule':{'evidence':copy.deepcopy(ev),'account_ids':['SYNTHETIC_DRY','SYNTHETIC_LIQUID']},
                'component_inventory':['SYNTHETIC_ENGINE_DRY','SYNTHETIC_FLUID_CHARGE'],
                'component_inventory_evidence':copy.deepcopy(ev),
                'physical_interfaces':{k:copy.deepcopy(ev) for k in PHYSICAL},
                'mass_items':[{'item_id':'synthetic_dry','basis':'SOURCE_DOCUMENTED_ITEM','frame_id':'SYNTHETIC_FRAME','loading_case_id':'SYNTHETIC_LOADING',
                               'account_id':'SYNTHETIC_DRY','evidence':copy.deepcopy(ev),'component_ids':['SYNTHETIC_ENGINE_DRY'],
                               'centre_m':[-2,-3,1],'quantity':1,'unit_mass_t':10}],
                'tank_contents':[{'item_id':'synthetic_content','basis':'SOURCE_DOCUMENTED_ITEM','frame_id':'SYNTHETIC_FRAME','loading_case_id':'SYNTHETIC_LOADING',
                                   'account_id':'SYNTHETIC_LIQUID','evidence':copy.deepcopy(ev),'component_ids':['SYNTHETIC_FLUID_CHARGE'],
                                   'centre_m':[4,-3,0],'tank_id':'SYNTHETIC_TANK','filled_volume_m3':2,'usable_volume_m3':3,'density_t_m3':0.8,
                                   'tank_state_evidence':copy.deepcopy(ev)}],
                'allowances':[{'id':'synthetic_not_counted','mass_t':9999}]})
        self.doc=doc

    def out(self):return reconcile(self.doc,self.root)
    def reject(self):
        out=self.out();self.assertEqual(out['status'],'REJECTED')
        self.assertTrue(all(r['physical_inventory_subtotal_t'] is None for r in out['cases']))
        self.assertFalse(out['physical_release'])
    def test_known_signed_sum_and_case_isolation(self):
        out=self.out();self.assertEqual(out['status'],'READY_FOR_INDEPENDENT_DOCUMENT_REVIEW')
        self.assertEqual(len(out['cases']),4)
        for r in out['cases']:
            self.assertEqual(r['physical_inventory_subtotal_t'],D('11.6'))
            self.assertEqual(r['signed_moments_tm'],[D('-13.6'),D('-34.8'),D('10')])
            self.assertEqual(r['subtotal_centre_m'][1],D('-3'))
            self.assertEqual(r['allowance_rows_excluded'],1)
        self.assertIsNone(out['whole_vessel_mass_t']);self.assertFalse(out['physical_release'])
    def test_missing_mass_not_zero(self):
        self.doc['cases'][0]['mass_items'][0]['unit_mass_t']=None
        out=self.out();self.assertEqual(out['status'],'INCOMPLETE');self.assertIsNone(out['cases'][0]['physical_inventory_subtotal_t'])
    def test_explicit_zero_is_retained(self):
        self.doc['cases'][0]['mass_items'][0]['unit_mass_t']=0
        out=self.out();self.assertEqual(out['cases'][0]['physical_inventory_subtotal_t'],D('1.6'))
    def test_double_counted_service_and_tank_charge(self):
        row=self.doc['cases'][0]['mass_items'][0]
        row['component_ids'].append('SYNTHETIC_FLUID_CHARGE');self.reject()
    def test_duplicate_tank_charge_under_different_item_identity(self):
        case=self.doc['cases'][0]
        duplicate=copy.deepcopy(case['tank_contents'][0])
        duplicate['item_id']='different_item_id'
        duplicate['component_ids']=['different_component_id']
        case['component_inventory'].append('different_component_id')
        case['tank_contents'].append(duplicate)
        self.reject()
    def test_malformed_unhashable_evidence_reference(self):
        self.doc['cases'][0]['frame']['geometry_evidence']['file_id']=[]
        self.reject()
    def test_historical_allowance_rejected(self):
        self.doc['cases'][0]['mass_items'][0]['basis']='HISTORICAL_ALLOWANCE';self.reject()
    def test_unallocated_inventory_stays_incomplete(self):
        self.doc['cases'][0]['component_inventory'].append('SYNTHETIC_MISSING_SUPPORT')
        out=self.out();self.assertEqual(out['status'],'INCOMPLETE');self.assertIsNone(out['cases'][0]['physical_inventory_subtotal_t'])
    def test_unapproved_account_rejected(self):
        self.doc['cases'][0]['mass_items'][0]['account_id']='W06';self.reject()
    def test_changed_source_bytes_rejected(self):
        (self.root/'fixture.txt').write_text('CHANGED');self.reject()
    def test_path_escape_rejected(self):
        self.doc['evidence_files']['synthetic']['path']='../fixture.txt';self.reject()
    def test_frame_mismatch_rejected(self):
        self.doc['cases'][0]['mass_items'][0]['frame_id']='OTHER_FRAME';self.reject()
    def test_loading_mismatch_rejected(self):
        self.doc['cases'][0]['tank_contents'][0]['loading_case_id']='OTHER_LOAD';self.reject()
    def test_separate_case_cannot_change_receiving_frame(self):
        case=self.doc['cases'][0]
        case['frame']['frame_id']='DIFFERENT_RECEIVING_FRAME'
        for item in case['mass_items']+case['tank_contents']:item['frame_id']='DIFFERENT_RECEIVING_FRAME'
        self.reject()
    def test_tank_capacity_not_fill(self):
        row=self.doc['cases'][0]['tank_contents'][0]
        row['filled_volume_m3']=None
        out=self.out();self.assertEqual(out['status'],'INCOMPLETE');self.assertIsNone(out['cases'][0]['physical_inventory_subtotal_t'])
    def test_overfill_rejected(self):
        self.doc['cases'][0]['tank_contents'][0]['filled_volume_m3']=4;self.reject()
    def test_nonfinite_mass_rejected(self):
        self.doc['cases'][0]['mass_items'][0]['unit_mass_t']='NaN';self.reject()
    def test_boolean_quantity_rejected(self):
        self.doc['cases'][0]['mass_items'][0]['quantity']=True;self.reject()
    def test_fake_release_rejected(self):
        self.doc['physical_release']=True;self.reject()
    @unittest.skipUnless((Path(__file__).parent.parent/'inputs'/'live_inventory_intake.json').exists(), 'private inventory excluded')
    def test_actual_blank_intake_remains_incomplete(self):
        actual=json.loads((Path(__file__).parent.parent/'inputs'/'live_inventory_intake.json').read_text())
        out=reconcile(actual,Path(__file__).parent)
        self.assertEqual(out['status'],'INCOMPLETE');self.assertEqual(len(out['cases']),4)
        self.assertTrue(all(c['physical_inventory_subtotal_t'] is None for c in out['cases']))
        self.assertFalse(out['physical_release'])

if __name__=='__main__':unittest.main(verbosity=2)

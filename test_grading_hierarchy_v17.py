#!/usr/bin/env python3
from __future__ import annotations

import unittest
import shutil
import subprocess
from pathlib import Path

import vision_calibration
import verified_grade_learning_v135 as verified

ROOT = Path(__file__).resolve().parent

UI_HARNESS = r'''
const fs = require('fs'), vm = require('vm'), assert = require('assert/strict');
const nodes = {}, timeouts = [];
function element(id) {
  let value = '';
  return nodes[id] = {value:'', listeners:{},
    get textContent(){ return value.replace(/<[^>]*>/g,''); },
    set textContent(text){ value=String(text); },
    get innerHTML(){ return value; }, set innerHTML(text){ value=String(text); },
    querySelector(){return null;}, closest(){return null;},
    addEventListener(type,handler){(this.listeners[type] ||= []).push(handler);}
  };
}
for (const id of ['qualityStatus','calibrationStatus','v30calibration',
  'v135VerifiedLearningStatus','saveValidation','recalcCalibration','resetCalibration',
  'calPSA','calBGS','calCGC','calTAG','calBRG']) element(id);
const context = {console, window:{}, document:{readyState:'loading', hidden:false,
  getElementById:id=>nodes[id] || null, addEventListener(){}},
  localStorage:{getItem(){return null;},setItem(){}},
  fetch:()=>new Promise(()=>{}),
  setTimeout:(handler,delay)=>timeouts.push({handler,delay}),
  setInterval(){return 1;},clearInterval(){},
  GRADING_COMPANIES:['PSA','BGS','CGC','TAG','BRG'],
  v30GetCal:()=>({PSA:{correction:-.75}}),
  v30GetValidation:()=>Array.from({length:10},(_,i)=>({
    official_result:true,certification_id:String(1000+i),pred:10,actual:9}))};
vm.createContext(context);
let guard=fs.readFileSync('grade_learning_guard_v135.js','utf8');
guard=guard.replace("if(document.readyState==='loading')",
  "window.__ui={patchLegacyUi,hook,setModel:value=>safeModel=value};if(document.readyState==='loading')");
vm.runInContext(guard,context);
const ui=context.window.__ui, api=context.window.TCGVerifiedLearningV135;
const html=fs.readFileSync('index.html','utf8'), start=html.indexOf('function v30Render(){');
vm.runInContext(html.slice(start,html.indexOf('window.v30ApplyCalibration=function(company,pred){',start)),context);
const disabled={ok:true,version:135,companies:{PSA:{n:0,enabled:false,correction:0}}};
'''


@unittest.skipUnless(shutil.which('node'), 'Node is required for actual browser-source regressions')
class VerifiedLearningUiTests(unittest.TestCase):
    def run_js(self, script):
        result = subprocess.run(['node', '-e', UI_HARNESS + script], cwd=ROOT,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def run_registration_js(self, script):
        self.run_js(r'''
for(const id of ['actualCompany','identityCardName','identityCardNumber',
 'identityRegion','learningCardKey','officialResult','certificationId','gradeCorrectionQuickStatus'])element(id);
nodes.actualCompany.focus=()=>{};
nodes.identityCardName.value='Pikachu';nodes.identityCardNumber.value='001';nodes.identityRegion.value='JP';
context.window.tcgIdentityGame='pokemon';context.window.tcgLastGrades={PSA:10};
context.window.TCGFeatureCategoryNav={openTarget:()=>true};
context.v30SetMode=()=>{};context.game='pokemon';
let flow=fs.readFileSync('auto_validation_flow.js','utf8');
flow=flow.replace("if(document.readyState==='loading')",
 'window.__syncIdentity=syncIdentity;if(document.readyState===\'loading\')');
vm.runInContext(flow,context);
vm.runInContext(html.slice(html.indexOf('function openGradeCorrectionRegistration(){'),
 html.indexOf('function openManualGradedPhotoRegistration(){')),context);
''' + script)

    def test_registration_button_shares_auto_key_provenance_and_updates_for_new_card(self):
        self.run_registration_js(r'''
context.window.__syncIdentity();context.openGradeCorrectionRegistration();
assert.equal(nodes.learningCardKey.value,'pokemon|JP|Pikachu|001');
nodes.identityCardName.value='Eevee';nodes.identityCardNumber.value='002';
context.window.tcgIdentityGame='onepiece';nodes.identityRegion.value='KR';
context.window.__syncIdentity();
assert.equal(nodes.learningCardKey.value,'onepiece|KR|Eevee|002');
context.openGradeCorrectionRegistration();
assert.equal(nodes.learningCardKey.value,'onepiece|KR|Eevee|002');
''')

    def test_registration_button_preserves_manual_edition_key(self):
        self.run_registration_js(r'''
nodes.learningCardKey.value='manual|set|printing|001';
context.window.__syncIdentity();context.openGradeCorrectionRegistration();
assert.equal(nodes.learningCardKey.value,'manual|set|printing|001');
nodes.identityCardName.value='Eevee';nodes.identityRegion.value='KR';
context.window.__syncIdentity();context.openGradeCorrectionRegistration();
assert.equal(nodes.learningCardKey.value,'manual|set|printing|001');
''')

    def test_registration_without_identity_manager_preserves_input_and_reports_review(self):
        self.run_registration_js(r'''
delete context.window.TCGGradeLearningIdentity;
nodes.learningCardKey.value='manual|set|printing|001';
context.openGradeCorrectionRegistration();
assert.equal(nodes.learningCardKey.value,'manual|set|printing|001');
assert(nodes.gradeCorrectionQuickStatus.textContent.includes('식별키'));
assert(nodes.gradeCorrectionQuickStatus.textContent.includes('확인'));
''')

    def test_server_disabled_model_replaces_local_correction_and_application_claim(self):
        self.run_js(r'''
ui.setModel(disabled); context.v30Render(); ui.patchLegacyUi();
assert.equal(nodes.calPSA.textContent,'0.00');
assert.equal(api.apply('PSA',10),10);
assert(!nodes.qualityStatus.textContent.includes('50%'));
assert(nodes.qualityStatus.textContent.includes('미적용'));
assert(nodes.calibrationStatus.textContent.includes('0건'));
''')

    def test_missing_model_is_unconfirmed_and_does_not_display_local_applied_correction(self):
        self.run_js(r'''
context.v30Render(); ui.patchLegacyUi();
assert.equal(nodes.calPSA.textContent,'-');
assert.equal(api.apply('PSA',10),10);
assert(nodes.qualityStatus.textContent.includes('확인 전'));
assert(nodes.qualityStatus.textContent.includes('미적용'));
''')

    def test_display_uses_same_bounded_company_and_vision_correction_as_apply(self):
        self.run_js(r'''
context.window.tcgVisionSnapshot={frontCenter:{worst:48},backCenter:{worst:48}};
ui.setModel({ok:true,version:135,companies:{PSA:{n:10,enabled:true,correction:-.75}},
 vision_profiles:{'PSA|centered|surface-low|q-balanced|single':{enabled:true,correction:-.75}}});
context.v30Render(); ui.patchLegacyUi();
assert.equal(nodes.calPSA.textContent,'-1.00');
assert.equal(api.apply('PSA',10),9);
assert(nodes.qualityStatus.textContent.includes('PSA'));
assert(!nodes.qualityStatus.textContent.includes('미적용'));
''')

    def test_save_recalculate_and_reset_restore_verified_summary_after_legacy_render(self):
        self.run_js(r'''
ui.hook(); ui.setModel(disabled);
for(const id of ['saveValidation','recalcCalibration','resetCalibration']){
 context.v30Render();
 for(const handler of nodes[id].listeners.click || [])handler();
 for(const timer of timeouts.splice(0))if(timer.delay===0)timer.handler();
 assert.equal(nodes.calPSA.textContent,'0.00',id);
 assert(nodes.qualityStatus.textContent.includes('미적용'),id);
}
''')

    def test_manual_learning_company_and_official_link_survive_repeated_identity_sync(self):
        self.run_js(r'''
for(const id of ['actualCompany','econCompany','identityCardName','identityCardNumber',
 'identityRegion','learningCardKey','certificationId','autoValidationStatus','autoVerifyOfficialLink'])element(id);
nodes.actualCompany.value='BGS';nodes.econCompany.value='PSA';
nodes.certificationId.value='0012345678';nodes.autoVerifyOfficialLink.style={};
let flow=fs.readFileSync('auto_validation_flow.js','utf8');
flow=flow.replace("if(document.readyState==='loading')",
 'window.__manual={syncManualPanel};if(document.readyState===\'loading\')');
vm.runInContext(flow,context);
for(let i=0;i<5;i++)context.window.__manual.syncManualPanel();
assert.equal(nodes.actualCompany.value,'BGS');
assert(nodes.autoVerifyOfficialLink.href.startsWith('https://www.beckett.com/'));
nodes.actualCompany.value='TAG';context.window.__manual.syncManualPanel();
assert.equal(nodes.actualCompany.value,'TAG');
assert(nodes.autoVerifyOfficialLink.href.startsWith('https://taggrading.com/'));
nodes.actualCompany.value='';nodes.econCompany.value='CGC';context.window.__manual.syncManualPanel();
assert.equal(nodes.actualCompany.value,'CGC');
''')

    def test_manual_card_key_survives_periodic_sync_and_card_context_change(self):
        self.run_js(r'''
for(const id of ['actualCompany','identityCardName','identityCardNumber',
 'identityRegion','learningCardKey'])element(id);
nodes.identityCardName.value='Pikachu';nodes.identityCardNumber.value='001';
nodes.identityRegion.value='JP';nodes.learningCardKey.value='manual|set|printing|001';
let flow=fs.readFileSync('auto_validation_flow.js','utf8');
flow=flow.replace("if(document.readyState==='loading')",
 'window.__manual={syncIdentity};if(document.readyState===\'loading\')');
vm.runInContext(flow,context);
for(let i=0;i<3;i++)context.window.__manual.syncIdentity();
assert.equal(nodes.learningCardKey.value,'manual|set|printing|001');
nodes.identityCardName.value='Different card';nodes.identityRegion.value='KR';
context.window.tcgIdentityGame='onepiece';context.window.__manual.syncIdentity();
assert.equal(nodes.learningCardKey.value,'manual|set|printing|001');
''')

    def test_auto_card_key_updates_only_for_card_identity_and_never_for_empty_identity(self):
        self.run_js(r'''
for(const id of ['actualCompany','identityCardName','identityCardNumber',
 'identityRegion','learningCardKey'])element(id);
let flow=fs.readFileSync('auto_validation_flow.js','utf8');
flow=flow.replace("if(document.readyState==='loading')",
 'window.__manual={syncIdentity};if(document.readyState===\'loading\')');
vm.runInContext(flow,context);
context.window.__manual.syncIdentity();
assert.equal(nodes.learningCardKey.value,'');
nodes.identityCardName.value='Pikachu';nodes.identityCardNumber.value='001';
nodes.identityRegion.value='JP';context.window.__manual.syncIdentity();
assert.equal(nodes.learningCardKey.value,'pokemon|JP|Pikachu|001');
context.window.tcgIdentityGame='onepiece';nodes.identityRegion.value='KR';
context.window.__manual.syncIdentity();
assert.equal(nodes.learningCardKey.value,'onepiece|KR|Pikachu|001');
nodes.learningCardKey.value='';context.window.__manual.syncIdentity();
assert.equal(nodes.learningCardKey.value,'','unchanged context must not refill a manually cleared key');
nodes.identityCardNumber.value='002';context.window.__manual.syncIdentity();
assert.equal(nodes.learningCardKey.value,'onepiece|KR|Pikachu|002');
nodes.identityCardName.value='';nodes.identityCardNumber.value='';
context.window.__manual.syncIdentity();assert.equal(nodes.learningCardKey.value,'');
''')


class GradingHierarchyV17Tests(unittest.TestCase):
    def test_index_uses_hierarchy_for_grade_estimation(self):
        source = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertIn('grading_vision_engine.js?v=160', source)
        self.assertIn('function gradingHierarchyAnalysis(base,oblique)', source)
        self.assertIn('frontHierarchy=gradingHierarchyAnalysis(F,FO)', source)
        self.assertIn('backHierarchy=gradingHierarchyAnalysis(B,BO)', source)
        self.assertIn('frontZones=frontHierarchy.stage3', source)
        self.assertIn('backZones=backHierarchy.stage3', source)
        self.assertIn('r=Math.max(frontHierarchy.surfaceRisk,backHierarchy.surfaceRisk)', source)
        self.assertIn('cornerRisk=Math.min(100,Math.max(frontHierarchy.cornerRisk,backHierarchy.cornerRisk', source)
        self.assertIn('1차 전체 → 2차 4분할 → 3차 8분할 정밀검사', source)

    def test_hierarchy_reuses_quality_and_oblique_bounds(self):
        source = (ROOT / "grading_vision_engine.js").read_text(encoding="utf-8")
        self.assertIn("providedQuality=null,providedObliqueQuality=null,providedObliqueBounds=null", source)
        self.assertIn("providedSurface=null,providedQuality=null,providedObliqueBounds=null", source)
        self.assertIn("providedConfig={},providedQuality=null,providedObliqueBounds=null", source)
        self.assertIn("obliqueQuality=obliqueInput?analyzeQuality(obliqueInput):null", source)
        self.assertIn("surface=analyzeSurface(baseInput,obliqueInput,bounds,providedConfig,quality,obliqueQuality,obliqueBounds)", source)
        self.assertIn("quadrants=analyzeFourQuadrants(baseInput,obliqueInput,bounds,providedConfig,surface,quality,obliqueBounds)", source)
        self.assertIn("zones=analyzeEightZones(baseInput,obliqueInput,bounds,providedConfig,quality,obliqueBounds)", source)

    def test_feature_contract_tracks_external_vision_engine(self):
        contract_source = (ROOT / "feature_contract.py").read_text(encoding="utf-8")
        self.assertIn('vision_engine = safe_read_text(base / "grading_vision_engine.js")', contract_source)
        for token in (
            '"analyzeWhitening"',
            '"quadrantCornerWorstRisk"',
            '"eightZoneWorst"',
            '"hierarchyDefectRisk"',
        ):
            self.assertIn(token, contract_source)

    def test_eight_zone_features_are_saved_for_verified_learning(self):
        source = (ROOT / "index.html").read_text(encoding="utf-8")
        for token in (
            'eightZoneWorstRisk',
            'eightZoneSurfaceWorstRisk',
            'eightZoneEdgeWorstRisk',
            'eightZoneCornerWorstRisk',
            'hierarchyDefectRisk',
            'hierarchyConfidence',
        ):
            self.assertIn(token, source)
            self.assertIn(token, verified._OPTIONAL_VISION_FIELDS)

    def test_calibration_bucket_uses_eight_zone_local_defect(self):
        vision = {
            "frontCenter": 48,
            "backCenter": 48,
            "surfaceRisk": 8,
            "quadrantSurfaceWorstRisk": 8,
            "quadrantWorstRisk": 8,
            "quadrantImbalance": 4,
            "eightZoneSurfaceWorstRisk": 42,
            "eightZoneWorstRisk": 66,
            "eightZoneImbalance": 52,
            "hierarchyDefectRisk": 66,
            "multiAngle": True,
        }
        self.assertEqual(
            vision_calibration.vision_bucket(vision),
            "centered|surface-high|q-local-defect|multi",
        )

    def test_legacy_verified_vision_bucket_remains_readable(self):
        vision = {
            "frontCenter": 48,
            "backCenter": 48,
            "surfaceRisk": 8,
            "quadrantSurfaceWorstRisk": 8,
            "quadrantWorstRisk": 8,
            "quadrantImbalance": 4,
            "multiAngle": True,
        }
        self.assertEqual(
            vision_calibration.vision_bucket(vision),
            "centered|surface-low|q-balanced|multi",
        )

    def test_browser_verified_guard_tries_modern_then_legacy_profile(self):
        source = (ROOT / "grade_learning_guard_v135.js").read_text(encoding="utf-8")
        self.assertIn("function currentVisionBuckets()", source)
        self.assertIn("localBand", source)
        self.assertIn("eightZoneWorstRisk", source)
        self.assertIn("for(const bucket of currentVisionBuckets())", source)
        self.assertIn("three-part bucket", source)

    def test_calibration_policy_documents_hierarchy_without_upward_learning(self):
        trained = vision_calibration.train_calibration([])
        policy = trained["policy"]
        self.assertTrue(policy["grading_hierarchy_1_4_8"])
        self.assertTrue(policy["eight_zone_features_isolated"])
        self.assertTrue(policy["legacy_verified_rows_backward_compatible"])
        self.assertFalse(policy["upward_correction_allowed"])
        self.assertFalse(policy["raw_image_model_retrained"])
        self.assertFalse(policy["official_grade_guaranteed"])


def load_tests(loader, tests, pattern):
    tests.addTests(loader.loadTestsFromName("execution.tests.test_tablet_feature_review_successor_20261203"))
    return tests


if __name__ == "__main__":
    unittest.main()

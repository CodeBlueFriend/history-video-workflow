import copy,hashlib,unittest
from history_workflow.image_review import validate,PROMPT_CHECKS,OUTPUT_CHECKS
from history_workflow.core import WorkflowError

class ImageReviewTests(unittest.TestCase):
    def record(self):
        prompt='全身站立，双鞋接地，字幕上方留出完整身体。'
        r={'prompt':prompt,'prompt_sha256':hashlib.sha256(prompt.encode()).hexdigest(),'image_sha256':'current-image'}
        for stage,keys in [('prompt_review',PROMPT_CHECKS),('output_review',OUTPUT_CHECKS)]:
            r[stage]={'reviewer':'test','reviewed_at':'2026-11-03','result':'PASS','actual_image_viewed':True,'checks':{k:{'result':'PASS','evidence':'具体检查依据'} for k in keys}}
        return r
    def test_current_review(self):validate(self.record(),'current-image')
    def test_replaced_image_invalidates_review(self):
        with self.assertRaises(WorkflowError):validate(self.record(),'new-image')
    def test_ground_failure_blocks_adoption(self):
        r=self.record();r['output_review']['checks']['support_contact']['result']='FAIL'
        with self.assertRaises(WorkflowError):validate(r,'current-image')
    def test_prompt_only_is_not_output_review(self):
        r=self.record();r['output_review']['actual_image_viewed']=False
        with self.assertRaises(WorkflowError):validate(r,'current-image')

import hashlib
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

from assethub_backend.providers import bailian

experiment = runpy.run_path(str(Path(__file__).parents[2] / "reports/retrieval/opt/embedding.py"))


class QueryInstructionTests(unittest.TestCase):
    def test_only_text_uses_a_separate_cache_and_reverts(self):
        value = "白色衬衫".encode()
        image = b"\xff\xd8test"
        replies = [json.dumps({"output": {"embeddings": [{"embedding": [x]*1024}]}})
                   for x in (1, 2)]
        with (tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ),
              patch.multiple(bailian, ENGINE="bailian", CONSENT=True, KEY="test",
                             REGION="cn-beijing", SPACE=""),
              patch.object(bailian, "billing") as billing,
              patch.object(bailian, "send", side_effect=replies) as send):
            os.environ.pop("AH_QUERY_INSTRUCTION", None)
            root = Path(tmp)
            plain = bailian.embedding_file(root, value, "text")
            legacy = b"dashscope.aliyuncs.com:qwen3-vl-embedding:1024:text:"
            self.assertEqual(plain.stem, hashlib.sha256(legacy + value).hexdigest())
            bailian.embed(root, value, "text")
            self.assertEqual(send.call_args.args[0]["input"]["contents"], [{"text": value.decode()}])
            original_image = bailian.embedding_file(root, image, "image")
            os.environ["AH_QUERY_INSTRUCTION"] = "1"
            self.assertEqual(bailian.embedding_file(root, image, "image"), original_image)
            trial = bailian.embedding_file(root, value, "text")
            self.assertNotEqual(trial, plain)
            with self.assertRaises(PermissionError):
                bailian.embed(root, value, "text", cache_only=True)
            send.assert_called_once()
            billing.reserve.assert_called_once()
            bailian.embed(root, value, "text")
            body = send.call_args.args[0]
            query = body["input"]["contents"][0]["text"]
            self.assertEqual(query, value.decode())
            self.assertEqual(body["parameters"], {"dimension": 1024, "enable_fusion": False,
                "instruct": "Retrieve product images and video frames matching the visible details in the query."})
            self.assertTrue(trial.exists())
            self.assertEqual(bailian.embed(root, value, "text", cache_only=True)[0][0], 2)
            os.environ["AH_QUERY_INSTRUCTION"] = "0"
            self.assertEqual(bailian.embed(root, value, "text", cache_only=True)[0][0], 1)
            self.assertEqual(send.call_count, 2)


class OfflineEmbeddingTests(unittest.TestCase):
    def test_request_builder(self):
        build = experiment["document_request"]
        jpeg = b"\xff\xd8sample"
        self.assertEqual(len(build(jpeg, 1024)["input"]["contents"]), 1)
        fused = build(jpeg, 2560, "衬衫")
        self.assertEqual(fused["parameters"], {"dimension": 2560, "enable_fusion": True})
        self.assertEqual(fused["input"]["contents"][1], {"text": "衬衫"})
        with self.assertRaises(ValueError):
            build(jpeg, 1024, " ")

    def test_paired_offline_metrics_and_validation(self):
        data = {"gold": {"q": ["0", "8"]}}
        for dim in (1024, 2560):
            rows = {str(i): [1, i] + [0]*(dim-2) for i in range(10)}
            data[str(dim)] = {"query": {"q": rows["0"]}, "pure": rows, "fused": dict(rows)}
        evaluate = experiment["evaluate"]
        results = evaluate(data)["metrics"]
        self.assertEqual(len(results), 4)
        for metrics in results.values():
            self.assertEqual(metrics["recall@5"], .5)
            self.assertEqual(metrics["precision@5"], .2)
            self.assertEqual(metrics["recall@10"], 1.)
        for dim in (1024, 2560):
            data[str(dim)]["query_instruct"] = {"q": data[str(dim)]["pure"]["9"]}
        results = evaluate(data)["metrics"]
        self.assertEqual(len(results), 8)
        self.assertIn("2560_fused_instruct", results)
        rows = data["2560"]["fused"]
        rows.pop("1")
        with self.assertRaises(ValueError):
            evaluate(data)
        for invalid in ([0]*2560, [float("nan")]*2560, [1]*1024):
            rows["1"] = invalid
            with self.assertRaises(ValueError):
                evaluate(data)

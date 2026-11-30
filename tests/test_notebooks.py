"""APIとColabを模擬し、教材をセル順に実行する。課金するAPI呼び出しは行わない。"""

import ast
import base64
import contextlib
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import shlex
import shutil
import sys
import tempfile
from types import ModuleType, SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch
from urllib.parse import unquote, urlparse
import wave

import nbformat
import numpy as np
import pandas as pd
from IPython.core.inputtransformer2 import TransformerManager

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("MPLBACKEND", "Agg")
NOTEBOOKS = sorted(ROOT.glob("chapter*/**/*.ipynb"))


def read_notebook(path):
    return nbformat.read(path, as_version=4)


def app_source(path, index=-1):
    return [cell.source.split("\n", 1)[1] for cell in read_notebook(path).cells
            if cell.cell_type == "code" and cell.source.startswith("%%writefile app.py")][index]


class Connection:
    def __init__(self):
        self.session = NS(update=Mock())
        self.conversation = NS(item=NS(create=Mock()))
        self.response = NS(create=Mock())

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def __iter__(self):
        return iter([NS(type="response.output_audio.delta", delta=base64.b64encode(b"\x01\x00" * 8).decode()),
                     NS(type="response.done")])


class FakeAPI:
    def __init__(self):
        self.calls = []
        self.lookup = {}
        df = pd.read_csv(ROOT / "data/embeddings_data/fine_food_reviews_with_embeddings_1k.csv", index_col=0)
        for _, row in df.iterrows():
            self.lookup[row.combined.replace("\n", " ")] = ast.literal_eval(row.embedding)
        self.connection = Connection()
        self.chat = NS(completions=NS(create=self.chat_create))
        self.embeddings = NS(create=self.embed)
        self.images = NS(generate=self.image, edit=self.image)
        self.realtime = NS(connect=lambda **kwargs: self.connection)

    def chat_create(self, **kwargs):
        self.calls.append(kwargs)
        assert "messages" in kwargs and "input" not in kwargs
        return NS(choices=[NS(message=NS(content="テスト用の回答です。"))],
                  usage=NS(prompt_tokens=42, completion_tokens=12, total_tokens=54))

    def embed(self, *, model, input):
        texts = [input] if isinstance(input, str) else input
        data = []
        for i, text in enumerate(texts):
            vector = self.lookup.get(text.replace("\n", " "))
            if vector is None:
                seed = int.from_bytes(hashlib.sha256(text.encode()).digest()[:4], "little")
                vector = np.random.default_rng(seed).normal(size=1536)
                vector = (vector / np.linalg.norm(vector)).tolist()
            data.append(NS(index=i, embedding=vector))
        return NS(data=data)

    def image(self, **kwargs):
        from PIL import Image
        output = io.BytesIO()
        Image.new("RGB", (8, 8), "white").save(output, "PNG")
        return NS(data=[NS(b64_json=base64.b64encode(output.getvalue()).decode())])


@contextlib.contextmanager
def colab_session(api):
    """各ノートブックを新しい/content相当のフォルダーで実行する。"""
    previous = Path.cwd()
    with tempfile.TemporaryDirectory() as tmp:
        colab = ModuleType("google.colab")
        colab.userdata = NS(get=lambda name: "test-only")
        os.chdir(tmp)
        sys.path.insert(0, tmp)
        sys.modules.pop("speech", None)
        importlib.invalidate_caches()
        previous_colab = sys.modules.get("google.colab")
        sys.modules["google.colab"] = colab
        with patch("openai.OpenAI", return_value=api):
            try:
                yield Path(tmp)
            finally:
                os.chdir(previous)
                sys.path.remove(tmp)
                sys.modules.pop("speech", None)
                if previous_colab is None:
                    sys.modules.pop("google.colab", None)
                else:
                    sys.modules["google.colab"] = previous_colab


def run_notebook(path):
    """インストール・画面表示を除き、認証・取得・ファイル作成も含めて順に実行する。"""
    scope = {"display": lambda *args: [item.load() for item in args if hasattr(item, "load")], "__name__": "__main__"}
    for i, cell in enumerate(read_notebook(path).cells, 1):
        if cell.cell_type != "code":
            continue
        text = cell.source
        if "serve_kernel_port_as_iframe" in text:
            continue
        if text.startswith("%%writefile"):
            header, body = text.split("\n", 1)
            Path(header.split()[1]).write_text(body, encoding="utf-8")
            continue
        python = []
        for line in text.splitlines():
            if line.startswith("!wget"):
                args = shlex.split(line[1:])
                relative = unquote(urlparse(args[2]).path.split("/main/", 1)[1])
                shutil.copyfile(ROOT / relative, args[4])
            elif not line.startswith(("%", "!")):
                python.append(line)
        try:
            exec(compile("\n".join(python), f"{path.name}:cell-{i}", "exec"), scope)
        except Exception as error:
            raise AssertionError(f"{path.name}:cell-{i}: {error}") from error
    return scope


class CourseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = FakeAPI()

    def test_notebooks_are_valid_and_self_contained(self):
        self.assertEqual(len(NOTEBOOKS), 13)
        transformer = TransformerManager()
        for path in NOTEBOOKS:
            with self.subTest(path=path.name):
                nb = read_notebook(path)
                nbformat.validate(nb)
                self.assertIn("colab.research.google.com", nb.cells[0].source)
                self.assertIn('userdata.get("OPENAI_API_KEY")', nb.cells[3].source)
                self.assertLess(len(nb.cells[3].source.splitlines()), 20)
                for cell in nb.cells:
                    self.assertNotIn("utils.", cell.source)
                    self.assertNotIn("git clone", cell.source)
                    self.assertNotIn("client.responses", cell.source)
                    if cell.cell_type != "code":
                        continue
                    self.assertEqual(cell.outputs, [])
                    text = cell.source
                    if text.startswith("%%writefile"):
                        text = text.split("\n", 1)[1]
                    else:
                        text = transformer.transform_cell(text)
                    tree = ast.parse(text)
                    self.assertFalse(any(isinstance(node, (ast.Try, ast.Raise, ast.ClassDef)) for node in ast.walk(tree)))

    def test_all_notebooks_run_in_cell_order(self):
        import matplotlib.pyplot as plt
        import tiktoken
        from threadpoolctl import threadpool_limits
        with patch.object(tiktoken, "get_encoding") as encoding:
            encoding.return_value.encode.side_effect = lambda text: list(text)
            for path in NOTEBOOKS:
                with self.subTest(path=path.name), colab_session(self.api), contextlib.redirect_stdout(io.StringIO()), threadpool_limits(limits=1):
                    scope = run_notebook(path)
                    if path.parent.name == "chapter4":
                        self.assertEqual(scope["embedding_model"], "text-embedding-3-small")
                    if path.parent.name == "exercise" and path.parent.parent.name == "chapter4":
                        result = pd.read_csv("recipes_embedding.csv")
                        self.assertEqual(len(result), 157)
                    plt.close("all")

    def test_review_csv_preserved(self):
        path = ROOT / "data/embeddings_data/fine_food_reviews_with_embeddings_1k.csv"
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),
                         "4722b4c7eeba136f050107ee9098d447fb67c4fbdcaa603f03651b268ce59ed6")
        self.assertEqual(len(pd.read_csv(path)), 1000)

    def test_chat_app_calls_api_on_send(self):
        from streamlit.testing.v1 import AppTest
        path = next(p for p in NOTEBOOKS if p.name.endswith("Chat Completions.ipynb"))
        self.api.calls.clear()
        with colab_session(self.api):
            app = AppTest.from_string(app_source(path)).run()
            self.assertFalse(app.exception)
            self.assertEqual(len(self.api.calls), 0)
            app.text_input[0].input("こんにちは").run()
            self.assertEqual(len(self.api.calls), 0)
            app.button[0].click().run()
            self.assertFalse(app.exception)
            self.assertEqual(self.api.calls[0]["messages"][0]["content"], "こんにちは")
            self.assertEqual(app.markdown[-1].value, "テスト用の回答です。")

    def test_chat_history_is_reused(self):
        from streamlit.testing.v1 import AppTest
        path = next(p for p in NOTEBOOKS if "オプション" in p.name)
        self.api.calls.clear()
        with colab_session(self.api):
            app = AppTest.from_string(app_source(path)).run()
            app.chat_input[0].set_value("私は猫が好きです").run()
            app.chat_input[0].set_value("何が好きだと言いましたか").run()
            self.assertFalse(app.exception)
            self.assertEqual(len(self.api.calls), 2)
            self.assertEqual(len(app.session_state.messages), 5)
            self.assertEqual(app.session_state.messages[2]["role"], "assistant")

    def test_image_app_saves_png(self):
        from streamlit.testing.v1 import AppTest
        path = next(p for p in NOTEBOOKS if p.parent.name == "chapter3" and "GPTImage" in p.name)
        with colab_session(self.api):
            app = AppTest.from_string(app_source(path)).run()
            app.text_input[0].input("白い猫").run()
            app.button[0].click().run()
            self.assertFalse(app.exception)
            self.assertTrue(Path("generated_image.png").read_bytes().startswith(b"\x89PNG"))

    def test_speech_events_produce_wav(self):
        path = next(p for p in NOTEBOOKS if p.parent.name == "chapter3" and "Text-to-speech" in p.name)
        with colab_session(self.api), contextlib.redirect_stdout(io.StringIO()):
            source = next(cell.source.split("\n", 1)[1] for cell in read_notebook(path).cells
                          if cell.cell_type == "code" and cell.source.startswith("%%writefile speech.py"))
            scope = {}
            exec(source, scope)
            filename = scope["text_to_speech"]("こんにちは")
            with wave.open(filename, "rb") as wav:
                self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 24000))
                self.assertEqual(wav.readframes(8), b"\x01\x00" * 8)
            sent = self.api.connection.conversation.item.create.call_args.kwargs["item"]
            self.assertEqual(sent["content"][0]["text"], "こんにちは")


if __name__ == "__main__":
    unittest.main()

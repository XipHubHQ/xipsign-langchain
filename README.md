# langchain-xipsign

XipSign's tools for LangChain: find envelopes and see who still has to sign, get the signed copy,
and, with your approval, cancel an envelope or send a PDF for signature.

## Install

```sh
pip install langchain-xipsign
```

## Use

Make a key in the [developer console](https://developer.xipsign.com/console/keys), then:

```python
import os

from langchain_xipsign import XipSignToolkit
from xipsign import XipSign

xipsign = XipSign(api_key=os.environ["XIPSIGN_KEY"])
tools = XipSignToolkit(client=xipsign).get_tools()
```

The tools are `find_envelopes`, `get_envelope` and `get_signed_document`.

## Cancel and send

`void_envelope` is added where you give `approve`, and `send_envelope` where you give `approve` and
`read_document`. Neither runs unless `approve` answers `True`, and `send_envelope` reads a PDF
through your function alone.

```python
from pathlib import Path


def approve(tool: str, arguments: dict) -> bool:
    return input(f"Run {tool} with {arguments}? (yes/no) ") == "yes"


def read_document(name: str) -> bytes:
    return (Path("contracts") / Path(name).name).read_bytes()


tools = XipSignToolkit(client=xipsign, approve=approve, read_document=read_document).get_tools()
```

A test key's envelopes are free and watermarked TEST; a live key's can be charged. Both email the
recipients.

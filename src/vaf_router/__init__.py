"""
VAF Router
==========
A small server that speaks Ollama's API and sends each model name where
it lives: to Ollama, another Ollama, or a server of the OpenAI API
(llama-server, Gufo, vLLM, a cloud provider), translated. Clients of
Ollama, Visual Agent Forge among them, then reach all of them through
one address. It imports nothing of Visual Agent Forge.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

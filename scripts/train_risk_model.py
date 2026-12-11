#!/usr/bin/env python3
"""Run the full ComplyDrive pipeline: bootstrap, knowledge, train, evaluate, batch score."""

from complydrive.pipeline.etl import run_pipeline

if __name__ == "__main__":
    result = run_pipeline(auto_approve_knowledge=True)
    print("Pipeline complete:", result)

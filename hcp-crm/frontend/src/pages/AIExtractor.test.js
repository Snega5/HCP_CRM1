import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AIExtractor from "./AIExtractor";
import { extractPatientInfo } from "../services/extractorService";
import { createPatient } from "../services/patientService";

jest.mock("../services/api", () => ({}));
jest.mock("../services/extractorService", () => ({ extractPatientInfo: jest.fn() }));
jest.mock("../services/patientService", () => ({ createPatient: jest.fn() }));
jest.mock("../context/NotificationContext", () => ({ useNotify: () => ({ success: jest.fn() }) }));

test("dictation extracts final speech and waits for review before saving", async () => {
  global.IS_REACT_ACT_ENVIRONMENT = true;
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  let mic;
  window.SpeechRecognition = class {
    start() { mic = this; }
    stop() { this.onend(); }
    abort() {}
  };
  try {
    extractPatientInfo.mockResolvedValue({ extracted: { patient_name: "Priya", age: 28 } });
    await act(async () => root.render(<AIExtractor />));
    const button = host.querySelector(".voice-controls button");
    await act(async () => button.click());
    const transcript = "Priya is 28 years old";
    const result = Object.assign([{ transcript }], { isFinal: true });
    await act(async () => mic.onresult({ results: [result] }));
    await act(async () => button.click());
    expect(extractPatientInfo).toHaveBeenCalledWith(transcript);
    expect(host.querySelector('[name="full_name"]').value).toBe("Priya");
    expect(createPatient).not.toHaveBeenCalled();
    await act(async () => host.querySelector('.form-actions .btn-primary').click());
    expect(createPatient).toHaveBeenCalledWith(expect.objectContaining({ full_name: "Priya", age: 28 }));
  } finally {
    await act(async () => root.unmount());
    host.remove();
    delete window.SpeechRecognition;
    delete global.IS_REACT_ACT_ENVIRONMENT;
  }
});

import { render, screen, fireEvent } from "@testing-library/react";
import { describe, it, expect, vi } from "vitest";
import SecureButton from "../../components/ui/SecureButton";

// Mock the SecureAccessModal since we just want to test the button interaction
vi.mock("../../components/ui/SecureAccessModal", () => {
  return {
    default: ({ isOpen, onClose, targetUrl, title }: any) => {
      return isOpen ? (
        <div data-testid="mock-modal">
          <h2>{title}</h2>
          <p>{targetUrl}</p>
          <button onClick={onClose} data-testid="mock-close-btn">
            Close
          </button>
        </div>
      ) : null;
    },
  };
});

describe("SecureButton Component", () => {
  it("renders the button with the correct label", () => {
    render(<SecureButton label="Access Data" targetUrl="/dashboard" />);

    expect(screen.getByText("Access Data")).toBeInTheDocument();
  });

  it("opens the SecureAccessModal when clicked", () => {
    render(
      <SecureButton
        label="Access Data"
        targetUrl="/dashboard"
        modalTitle="Secure Login"
      />,
    );

    // Modal should not be present initially
    expect(screen.queryByTestId("mock-modal")).not.toBeInTheDocument();

    // Click the button
    fireEvent.click(screen.getByText("Access Data"));

    // Modal should now be visible with correct props passed
    expect(screen.getByTestId("mock-modal")).toBeInTheDocument();
    expect(screen.getByText("Secure Login")).toBeInTheDocument();
    expect(screen.getByText("/dashboard")).toBeInTheDocument();
  });

  it("closes the SecureAccessModal when onClose is triggered", () => {
    render(<SecureButton label="Access Data" targetUrl="/dashboard" />);

    fireEvent.click(screen.getByText("Access Data"));
    expect(screen.getByTestId("mock-modal")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("mock-close-btn"));
    expect(screen.queryByTestId("mock-modal")).not.toBeInTheDocument();
  });
});
